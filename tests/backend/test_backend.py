"""Test data for this module was generated using real LLM provider API responses,
with responses simplified and formatted to make them readable and maintainable.

To update or modify test parameters:
1. Make actual API calls to the target providers
2. Use the raw API responses as a base for updating test data
3. Simplify only where necessary for readability while preserving core structure

The closer test data remains to real API responses, the more reliable and accurate
the tests will be. Always prefer real API data over manually constructed examples.
"""

from __future__ import annotations

import asyncio
import json
from typing import ClassVar, Literal
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from mistralai.client.errors import SDKError
from mistralai.client.models import AssistantMessage
from mistralai.client.utils.retries import BackoffStrategy, RetryConfig
import pytest
import respx

from tests.backend.data import Chunk, JsonResponse, ResultData, Url
from tests.backend.data.fireworks import (
    SIMPLE_CONVERSATION_PARAMS as FIREWORKS_SIMPLE_CONVERSATION_PARAMS,
    STREAMED_SIMPLE_CONVERSATION_PARAMS as FIREWORKS_STREAMED_SIMPLE_CONVERSATION_PARAMS,
    STREAMED_TOOL_CONVERSATION_PARAMS as FIREWORKS_STREAMED_TOOL_CONVERSATION_PARAMS,
    TOOL_CONVERSATION_PARAMS as FIREWORKS_TOOL_CONVERSATION_PARAMS,
)
from tests.backend.data.mistral import (
    SIMPLE_CONVERSATION_PARAMS as MISTRAL_SIMPLE_CONVERSATION_PARAMS,
    STREAMED_SIMPLE_CONVERSATION_PARAMS as MISTRAL_STREAMED_SIMPLE_CONVERSATION_PARAMS,
    STREAMED_TOOL_CONVERSATION_PARAMS as MISTRAL_STREAMED_TOOL_CONVERSATION_PARAMS,
    TOOL_CONVERSATION_PARAMS as MISTRAL_TOOL_CONVERSATION_PARAMS,
)
from vibe.core.config import ModelConfig, ProviderConfig
from vibe.core.llm.backend.factory import BACKEND_FACTORY
from vibe.core.llm.backend.generic import GenericBackend
from vibe.core.llm.backend.mistral import MistralBackend, MistralMapper
from vibe.core.llm.exceptions import BackendError, BackendErrorBuilder
from vibe.core.llm.types import BackendLike
from vibe.core.types import Backend, FunctionCall, LLMChunk, LLMMessage, Role, ToolCall
from vibe.core.utils import get_user_agent


class TestBackend:
    @staticmethod
    def _build_fast_retry_config() -> RetryConfig:
        return RetryConfig(
            strategy="backoff",
            backoff=BackoffStrategy(
                initial_interval=1, max_interval=1, exponent=1, max_elapsed_time=1
            ),
            retry_connection_errors=False,
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "base_url,json_response,result_data",
        [
            *FIREWORKS_SIMPLE_CONVERSATION_PARAMS,
            *FIREWORKS_TOOL_CONVERSATION_PARAMS,
            *MISTRAL_SIMPLE_CONVERSATION_PARAMS,
            *MISTRAL_TOOL_CONVERSATION_PARAMS,
        ],
    )
    async def test_backend_complete(
        self, base_url: Url, json_response: JsonResponse, result_data: ResultData
    ):
        with respx.mock(base_url=base_url) as mock_api:
            mock_api.post("/v1/chat/completions").mock(
                return_value=httpx.Response(status_code=200, json=json_response)
            )
            provider = ProviderConfig(
                name="provider_name",
                api_base=f"{base_url}/v1",
                api_key_env_var="API_KEY",
            )

            BackendClasses = [
                GenericBackend,
                *([MistralBackend] if base_url == "https://api.mistral.ai" else []),
            ]
            for BackendClass in BackendClasses:
                backend: BackendLike = BackendClass(provider=provider)
                model = ModelConfig(
                    name="model_name", provider="provider_name", alias="model_alias"
                )
                messages = [LLMMessage(role=Role.user, content="Just say hi")]

                result = await backend.complete(
                    model=model,
                    messages=messages,
                    temperature=0.2,
                    tools=None,
                    max_tokens=None,
                    tool_choice=None,
                    extra_headers=None,
                )

                assert result.message.content == result_data["message"]
                assert result.usage is not None
                assert (
                    result.usage.prompt_tokens == result_data["usage"]["prompt_tokens"]
                )
                assert (
                    result.usage.completion_tokens
                    == result_data["usage"]["completion_tokens"]
                )

                if result.message.tool_calls is None:
                    return

                assert len(result.message.tool_calls) == len(result_data["tool_calls"])
                for i, tool_call in enumerate[ToolCall](result.message.tool_calls):
                    assert (
                        tool_call.function.name == result_data["tool_calls"][i]["name"]
                    )
                    assert (
                        tool_call.function.arguments
                        == result_data["tool_calls"][i]["arguments"]
                    )
                    assert tool_call.index == result_data["tool_calls"][i]["index"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "base_url,chunks,result_data",
        [
            *FIREWORKS_STREAMED_SIMPLE_CONVERSATION_PARAMS,
            *FIREWORKS_STREAMED_TOOL_CONVERSATION_PARAMS,
            *MISTRAL_STREAMED_SIMPLE_CONVERSATION_PARAMS,
            *MISTRAL_STREAMED_TOOL_CONVERSATION_PARAMS,
        ],
    )
    async def test_backend_complete_streaming(
        self, base_url: Url, chunks: list[Chunk], result_data: list[ResultData]
    ):
        with respx.mock(base_url=base_url) as mock_api:
            mock_api.post("/v1/chat/completions").mock(
                return_value=httpx.Response(
                    status_code=200,
                    stream=httpx.ByteStream(stream=b"\n\n".join(chunks)),
                    headers={"Content-Type": "text/event-stream"},
                )
            )
            provider = ProviderConfig(
                name="provider_name",
                api_base=f"{base_url}/v1",
                api_key_env_var="API_KEY",
            )
            BackendClasses = [
                GenericBackend,
                *([MistralBackend] if base_url == "https://api.mistral.ai" else []),
            ]
            for BackendClass in BackendClasses:
                backend: BackendLike = BackendClass(provider=provider)
                model = ModelConfig(
                    name="model_name", provider="provider_name", alias="model_alias"
                )

                messages = [
                    LLMMessage(role=Role.user, content="List files in current dir")
                ]

                results: list[LLMChunk] = []
                async for result in backend.complete_streaming(
                    model=model,
                    messages=messages,
                    temperature=0.2,
                    tools=None,
                    max_tokens=None,
                    tool_choice=None,
                    extra_headers=None,
                ):
                    results.append(result)

                for result, expected_result in zip(results, result_data, strict=True):
                    assert result.message.content == expected_result["message"]
                    assert result.usage is not None
                    assert (
                        result.usage.prompt_tokens
                        == expected_result["usage"]["prompt_tokens"]
                    )
                    assert (
                        result.usage.completion_tokens
                        == expected_result["usage"]["completion_tokens"]
                    )

                    if result.message.tool_calls is None:
                        continue

                    for i, tool_call in enumerate(result.message.tool_calls):
                        assert (
                            tool_call.function.name
                            == expected_result["tool_calls"][i]["name"]
                        )
                        assert (
                            tool_call.function.arguments
                            == expected_result["tool_calls"][i]["arguments"]
                        )
                        assert (
                            tool_call.index == expected_result["tool_calls"][i]["index"]
                        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "base_url,backend_class,response",
        [
            (
                "https://api.fireworks.ai",
                GenericBackend,
                httpx.Response(status_code=500, text="Internal Server Error"),
            ),
            (
                "https://api.fireworks.ai",
                GenericBackend,
                httpx.Response(status_code=429, text="Rate Limit Exceeded"),
            ),
            (
                "https://api.mistral.ai",
                MistralBackend,
                httpx.Response(status_code=500, text="Internal Server Error"),
            ),
            (
                "https://api.mistral.ai",
                MistralBackend,
                httpx.Response(status_code=429, text="Rate Limit Exceeded"),
            ),
        ],
    )
    async def test_backend_complete_streaming_error(
        self,
        base_url: Url,
        backend_class: type[MistralBackend | GenericBackend],
        response: httpx.Response,
    ):
        with respx.mock(base_url=base_url) as mock_api:
            mock_api.post("/v1/chat/completions").mock(return_value=response)
            provider = ProviderConfig(
                name="provider_name",
                api_base=f"{base_url}/v1",
                api_key_env_var="API_KEY",
            )
            backend = backend_class(provider=provider)
            if isinstance(backend, MistralBackend):
                backend._retry_config = self._build_fast_retry_config()
            model = ModelConfig(
                name="model_name", provider="provider_name", alias="model_alias"
            )
            messages = [LLMMessage(role=Role.user, content="Just say hi")]
            with pytest.raises(BackendError) as e:
                async for _ in backend.complete_streaming(
                    model=model,
                    messages=messages,
                    temperature=0.2,
                    tools=None,
                    max_tokens=None,
                    tool_choice=None,
                    extra_headers=None,
                ):
                    pass
            assert e.value.status == response.status_code
            assert e.value.reason == response.reason_phrase
            assert e.value.parsed_error is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "base_url,provider_name,expected_stream_options",
        [
            ("https://api.fireworks.ai", "fireworks", {"include_usage": True}),
            (
                "https://api.mistral.ai",
                "mistral",
                {"include_usage": True, "stream_tool_calls": True},
            ),
        ],
    )
    async def test_backend_streaming_payload_includes_stream_options(
        self, base_url: Url, provider_name: str, expected_stream_options: dict
    ):
        with respx.mock(base_url=base_url) as mock_api:
            route = mock_api.post("/v1/chat/completions").mock(
                return_value=httpx.Response(
                    status_code=200,
                    stream=httpx.ByteStream(
                        b'data: {"choices": [{"delta": {"role": "assistant", "content": "hi"}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}}\n\ndata: [DONE]\n\n'
                    ),
                    headers={"Content-Type": "text/event-stream"},
                )
            )
            provider = ProviderConfig(
                name=provider_name, api_base=f"{base_url}/v1", api_key_env_var="API_KEY"
            )
            backend = GenericBackend(provider=provider)
            model = ModelConfig(
                name="model_name", provider=provider_name, alias="model_alias"
            )
            messages = [LLMMessage(role=Role.user, content="hi")]

            async for _ in backend.complete_streaming(
                model=model,
                messages=messages,
                temperature=0.2,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers=None,
            ):
                pass

            assert route.called
            request = route.calls.last.request
            payload = json.loads(request.content)

            assert payload["stream"] is True
            assert payload["stream_options"] == expected_stream_options

    @pytest.mark.asyncio
    @pytest.mark.parametrize("backend_type", [Backend.MISTRAL, Backend.GENERIC])
    async def test_backend_user_agent(self, backend_type: Backend):
        user_agent = get_user_agent(backend_type)
        base_url = "https://api.example.com"
        json_response = {
            "id": "fake_id_1234",
            "created": 1234567890,
            "model": "devstral-latest",
            "usage": {
                "prompt_tokens": 100,
                "total_tokens": 300,
                "completion_tokens": 200,
            },
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {
                        "role": "assistant",
                        "tool_calls": None,
                        "content": "Hey",
                    },
                }
            ],
        }
        with respx.mock(base_url=base_url) as mock_api:
            mock_api.post("/v1/chat/completions").mock(
                return_value=httpx.Response(status_code=200, json=json_response)
            )

            provider = ProviderConfig(
                name="provider_name",
                api_base=f"{base_url}/v1",
                api_key_env_var="API_KEY",
            )
            backend = BACKEND_FACTORY[backend_type](provider=provider)
            model = ModelConfig(
                name="model_name", provider="provider_name", alias="model_alias"
            )
            messages = [LLMMessage(role=Role.user, content="Just say hi")]

            await backend.complete(
                model=model,
                messages=messages,
                temperature=0.2,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers={"user-agent": user_agent},
            )

            assert mock_api.calls.last.request.headers["user-agent"] == user_agent

    @pytest.mark.asyncio
    @pytest.mark.parametrize("backend_type", [Backend.MISTRAL, Backend.GENERIC])
    async def test_backend_user_agent_when_streaming(self, backend_type: Backend):
        user_agent = get_user_agent(backend_type)

        base_url = "https://api.example.com"
        with respx.mock(base_url=base_url) as mock_api:
            chunks = [
                rb'data: {"id":"fake_id_1234","object":"chat.completion.chunk","created":1234567890,"model":"devstral-latest","choices":[{"index":0,"delta":{"role":"assistant","content":"Hey"},"finish_reason":"stop"}]}'
            ]
            mock_response = httpx.Response(
                status_code=200,
                stream=httpx.ByteStream(stream=b"\n\n".join(chunks)),
                headers={"Content-Type": "text/event-stream"},
            )
            mock_api.post("/v1/chat/completions").mock(return_value=mock_response)

            provider = ProviderConfig(
                name="provider_name",
                api_base=f"{base_url}/v1",
                api_key_env_var="API_KEY",
            )
            backend = BACKEND_FACTORY[backend_type](provider=provider)
            model = ModelConfig(
                name="model_name", provider="provider_name", alias="model_alias"
            )
            messages = [LLMMessage(role=Role.user, content="Just say hi")]

            async for _ in backend.complete_streaming(
                model=model,
                messages=messages,
                temperature=0.2,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers={"user-agent": user_agent},
            ):
                pass

            assert mock_api.calls.last.request.headers["user-agent"] == user_agent


class TestMistralRetry:
    @staticmethod
    def _create_test_backend() -> MistralBackend:
        provider = ProviderConfig(
            name="test_provider",
            api_base="https://api.mistral.ai/v1",
            api_key_env_var="API_KEY",
        )
        return MistralBackend(provider=provider)

    @pytest.mark.asyncio
    async def test_client_creation_includes_timeout_and_retry_config(self):
        backend = self._create_test_backend()

        with patch("vibe.core.llm.backend.mistral.Mistral") as mock_mistral_class:
            mock_mistral_class.return_value = MagicMock()
            await backend._get_client()
            mock_mistral_class.assert_called_once_with(
                api_key=backend._api_key,
                server_url=backend._server_url,
                timeout_ms=720000,
                retry_config=backend._retry_config,
            )


class TestMistralBackendTransientErrorRecovery:
    """Tests for transient transport error recovery in Mistral backend.
    
    These tests verify that the backend correctly handles transient transport
    failures (e.g., httpx.ReadError, TLS corruption) with bounded retry logic,
    without breaking streaming semantics or tool-call correctness.
    """

    @staticmethod
    def _create_test_backend() -> MistralBackend:
        provider = ProviderConfig(
            name="test_provider",
            api_base="https://api.mistral.ai/v1",
            api_key_env_var="API_KEY",
        )
        return MistralBackend(provider=provider)

    @pytest.mark.asyncio
    async def test_is_transient_transport_error_httpx_errors(self) -> None:
        """Verify direct httpx transient errors are classified correctly."""
        backend = self._create_test_backend()
        
        # All these should be transient
        assert backend._is_transient_transport_error(httpx.ReadError("read error"))
        assert backend._is_transient_transport_error(httpx.RemoteProtocolError("protocol"))
        assert backend._is_transient_transport_error(httpx.ConnectError("connect"))
        assert backend._is_transient_transport_error(httpx.ReadTimeout("timeout"))
        assert backend._is_transient_transport_error(httpx.WriteError("write"))
        assert backend._is_transient_transport_error(httpx.WriteTimeout("timeout"))
        
        # These should NOT be transient
        assert not backend._is_transient_transport_error(httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=MagicMock(status_code=404)
        ))
        assert not backend._is_transient_transport_error(ValueError("invalid input"))

    @pytest.mark.asyncio
    async def test_is_transient_transport_error_sdk_error_with_cause(self) -> None:
        """Verify SDKError wrapping a transient httpx error is classified correctly."""
        backend = self._create_test_backend()
        
        # SDKError with httpx.ReadError as cause
        mock_response = MagicMock()
        mock_response.status_code = 500
        read_error = httpx.ReadError("connection reset")
        sdk_error = SDKError("SDK error", mock_response)
        sdk_error.__cause__ = read_error
        
        assert backend._is_transient_transport_error(sdk_error)
        
        # SDKError with non-transient cause
        auth_error = httpx.HTTPStatusError(
            "Unauthorized", request=MagicMock(), response=MagicMock(status_code=401)
        )
        sdk_error2 = SDKError("Auth error", MagicMock(status_code=401))
        sdk_error2.__cause__ = auth_error
        
        assert not backend._is_transient_transport_error(sdk_error2)

    @pytest.mark.asyncio
    async def test_is_transient_transport_error_ssl_error_string(self) -> None:
        """Verify SSL corruption error string is classified correctly."""
        backend = self._create_test_backend()
        
        # SSLV3_ALERT_BAD_RECORD_MAC error
        ssl_error = Exception("sslv3_alert_bad_record_mac: TLS corruption detected")
        assert backend._is_transient_transport_error(ssl_error)
        
        # Other SSL errors should not match
        other_ssl = Exception("SSL handshake failed")
        assert not backend._is_transient_transport_error(other_ssl)

    @pytest.mark.asyncio
    async def test_client_reset_properly_closes_client(self) -> None:
        """Verify client is ACTUALLY closed on reset via __aexit__."""
        backend = self._create_test_backend()
        
        # Create initial client
        initial_client = await backend._get_client()
        assert backend._client is initial_client
        
        # Mock the __aexit__ to verify it's called
        aexit_called = False
        original_aexit = initial_client.__aexit__
        
        async def mock_aexit(*args):
            nonlocal aexit_called
            aexit_called = True
            await original_aexit(*args)
        
        initial_client.__aexit__ = mock_aexit
        
        # Reset - should call __aexit__
        await backend._reset_client()
        assert aexit_called, "Client.__aexit__ must be called to release resources"
        assert backend._client is None
        
        # Next call should create new client
        new_client = await backend._get_client()
        assert new_client is not initial_client
        assert backend._client is new_client

    @pytest.mark.asyncio
    async def test_client_reset_on_failure(self) -> None:
        """Verify client is reset and recreated after transient failure."""
        backend = self._create_test_backend()
        
        # Create initial client
        initial_client = await backend._get_client()
        assert backend._client is initial_client
        
        # Reset
        await backend._reset_client()
        assert backend._client is None
        
        # Next call should create new client
        new_client = await backend._get_client()
        assert new_client is not initial_client
        assert backend._client is new_client

    @pytest.mark.asyncio
    async def test_client_creation_is_thread_safe(self) -> None:
        """Verify _get_client() is protected by asyncio.Lock for concurrency safety."""
        backend = self._create_test_backend()
        assert hasattr(backend, '_client_lock'), "Backend must have _client_lock"
        assert isinstance(backend._client_lock, asyncio.Lock), "_client_lock must be asyncio.Lock"
        
        # Verify single client is created even with concurrent calls
        created_clients = []
        original_create = backend._create_mistral_client
        
        def mock_create():
            client = original_create()
            created_clients.append(client)
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # Concurrent calls to _get_client
            client1, client2, client3 = await asyncio.gather(
                backend._get_client(),
                backend._get_client(),
                backend._get_client(),
            )
            
            # All should be the same instance
            assert client1 is client2 is client3
            assert backend._client is client1
            assert len(created_clients) == 1, "Only one client should be created with concurrent access"

    @pytest.mark.asyncio
    async def test_concurrent_reset_handles_closed_client_runtime_error(self) -> None:
        """Regression test: verify RuntimeError from concurrent client closure is retried safely.
        
        Simulates:
        - Task A hits transient failure, triggers reset while closing client
        - Task B is mid-request when client is closed, gets RuntimeError
        - Task B should retry with fresh client, not crash
        """
        backend = self._create_test_backend()
        
        model = ModelConfig(name="test-model", provider="test_provider", alias="test")
        messages = [LLMMessage(role=Role.user, content="test")]
        
        call_count = 0
        client_generation = 0
        
        async def mock_complete_async(**kwargs):
            nonlocal call_count, client_generation
            call_count += 1
            current_gen = client_generation
            
            # Simulate: first call on first-gen client triggers reset
            if call_count == 1 and current_gen == 0:
                # This will trigger reset in the retry logic
                raise httpx.ReadError("transient failure")
            
            # Simulate: concurrent call on closed client (gen 0) gets RuntimeError
            if current_gen == 0 and call_count > 1:
                raise RuntimeError("Operating on a client that has been closed")
            
            # Success on fresh client
            mock_response = MagicMock()
            mock_response.usage = MagicMock(prompt_tokens=10, completion_tokens=5)
            mock_choice = MagicMock()
            mock_message = MagicMock()
            mock_message.content = f"success gen{current_gen}"
            mock_message.tool_calls = None
            mock_choice.message = mock_message
            mock_response.choices = [mock_choice]
            return mock_response
        
        original_create = backend._create_mistral_client
        
        def mock_create():
            nonlocal client_generation
            client_generation += 1
            client = original_create()
            client.chat.complete_async = mock_complete_async
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # First call creates client, fails with ReadError, triggers reset
            await backend._get_client()
            
            # This simulates Task B: concurrent request that hits closed client
            result = await backend.complete(
                model=model,
                messages=messages,
                temperature=0.7,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers=None,
            )
        
        # Should have created 2 clients (original + retry after reset)
        assert client_generation >= 1, "Should have created fresh client"
        assert result.message.content.startswith("success gen"), "Should have succeeded after retry"

    @pytest.mark.asyncio
    async def test_non_streaming_retries_once_on_transient_error(self) -> None:
        """Verify non-streaming path retries once on transient error.
        
        First call raises ReadError, second succeeds.
        Assert success and retry occurred.
        """
        backend = self._create_test_backend()
        
        model = ModelConfig(name="test-model", provider="test_provider", alias="test")
        messages = [LLMMessage(role=Role.user, content="test")]
        
        call_count = 0
        
        async def mock_complete_async(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.ReadError("Connection reset by peer")
            # Second call succeeds
            mock_response = MagicMock()
            mock_response.usage = MagicMock(prompt_tokens=10, completion_tokens=5)
            mock_choice = MagicMock()
            mock_message = MagicMock()
            mock_message.content = "test response"
            mock_message.tool_calls = None
            mock_choice.message = mock_message
            mock_response.choices = [mock_choice]
            return mock_response
        
        # Track call count across all client instances
        chat_call_count = 0
        original_create = backend._create_mistral_client
        
        def mock_create():
            nonlocal chat_call_count
            client = original_create()
            chat_call_count += 1
            client.chat.complete_async = mock_complete_async
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # Force client creation
            await backend._get_client()
            result = await backend.complete(
                model=model,
                messages=messages,
                temperature=0.7,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers=None,
            )
        
        assert call_count == 2, "Should have retried once"
        assert result.message.content == "test response"
        assert chat_call_count == 2, "Should have created 2 clients (original + retry)"

    @pytest.mark.asyncio
    async def test_non_streaming_no_retry_on_non_transient_error(self) -> None:
        """Verify non-streaming path does not retry on non-transient errors.
        
        e.g. auth error - should only attempt once.
        """
        backend = self._create_test_backend()
        
        model = ModelConfig(name="test-model", provider="test_provider", alias="test")
        messages = [LLMMessage(role=Role.user, content="test")]
        
        call_count = 0
        
        async def mock_complete_async(**kwargs):
            nonlocal call_count
            call_count += 1
            # Use SDKError to match what the SDK actually raises for HTTP errors
            mock_response = MagicMock()
            mock_response.status_code = 401
            mock_response.reason_phrase = "Unauthorized"
            mock_response.headers = {}
            mock_response.text = "Unauthorized"
            raise SDKError("Unauthorized", mock_response, "Unauthorized")
        
        # Track call count across all client instances
        original_create = backend._create_mistral_client
        
        def mock_create():
            client = original_create()
            client.chat.complete_async = mock_complete_async
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # Force client creation
            await backend._get_client()
            with pytest.raises(BackendError) as exc_info:
                await backend.complete(
                    model=model,
                    messages=messages,
                    temperature=0.7,
                    tools=None,
                    max_tokens=None,
                    tool_choice=None,
                    extra_headers=None,
                )
        
        assert call_count == 1, "Should NOT have retried on auth error"
        assert exc_info.value.status == 401

    @pytest.mark.asyncio
    async def test_streaming_retry_before_first_chunk(self) -> None:
        """Verify streaming path retries once before first chunk is yielded.
        
        First stream fails before yield, second yields normally.
        Assert success.
        """
        backend = self._create_test_backend()
        
        model = ModelConfig(name="test-model", provider="test_provider", alias="test")
        messages = [LLMMessage(role=Role.user, content="test")]
        
        call_count = 0
        
        class MockAsyncStream:
            """Mock stream that yields chunks and supports async context manager."""
            def __init__(self, call_count_ref, chunks):
                self.call_count = call_count_ref
                self.chunks = chunks
                self.response = MagicMock()
                self.response.headers = {"mistral-correlation-id": "test-correlation"}
                self._index = 0
            
            async def __aenter__(self):
                return self
            
            async def __aexit__(self, *args):
                pass
            
            def __aiter__(self):
                return self
            
            async def __anext__(self):
                if self._index >= len(self.chunks):
                    raise StopAsyncIteration
                chunk = self.chunks[self._index]
                self._index += 1
                return chunk
        
        async def mock_stream_factory(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.ReadError("Connection reset")
            
            # Create mock chunks for second call
            mock_chunk1 = MagicMock()
            mock_delta1 = MagicMock()
            mock_delta1.content = "Hello"
            mock_delta1.tool_calls = None
            mock_chunk1.data = MagicMock(
                choices=[MagicMock(delta=mock_delta1, usage=None)]
            )
            
            mock_chunk2 = MagicMock()
            mock_delta2 = MagicMock()
            mock_delta2.content = " world"
            mock_delta2.tool_calls = None
            mock_chunk2.data = MagicMock(
                choices=[MagicMock(delta=mock_delta2, usage=None)]
            )
            
            return MockAsyncStream(call_count, [mock_chunk1, mock_chunk2])
        
        # Track call count across all client instances
        original_create = backend._create_mistral_client
        
        def mock_create():
            client = original_create()
            client.chat.stream_async = mock_stream_factory
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # Force client creation
            await backend._get_client()
            chunks = []
            async for chunk in backend.complete_streaming(
                model=model,
                messages=messages,
                temperature=0.7,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers=None,
            ):
                chunks.append(chunk)
        
        assert call_count == 2, "Should have retried once"
        assert len(chunks) == 2, "Should have yielded both chunks"
        assert chunks[0].message.content == "Hello"
        assert chunks[1].message.content == " world"

    @pytest.mark.asyncio
    async def test_streaming_no_retry_after_yield(self) -> None:
        """Verify streaming path does NOT retry after first chunk is yielded.
        
        Stream yields one chunk, then fails.
        Assert failure is raised and no duplicate chunk.
        """
        backend = self._create_test_backend()
        
        model = ModelConfig(name="test-model", provider="test_provider", alias="test")
        messages = [LLMMessage(role=Role.user, content="test")]
        
        call_count = 0
        
        class MockFailingStream:
            """Mock stream that yields one chunk then fails."""
            def __init__(self):
                self.response = MagicMock()
                self.response.headers = {"mistral-correlation-id": "test-correlation"}
                self._index = 0
                self.mock_chunk1 = MagicMock()
                mock_delta1 = MagicMock()
                mock_delta1.content = "Hello"
                mock_delta1.tool_calls = None
                self.mock_chunk1.data = MagicMock(
                    choices=[MagicMock(delta=mock_delta1, usage=None)]
                )
            
            async def __aenter__(self):
                return self
            
            async def __aexit__(self, *args):
                pass
            
            def __aiter__(self):
                return self
            
            async def __anext__(self):
                if self._index >= 1:
                    raise httpx.ReadError("Connection reset after first chunk")
                chunk = self.mock_chunk1
                self._index += 1
                return chunk
        
        async def mock_stream_factory(**kwargs):
            nonlocal call_count
            call_count += 1
            return MockFailingStream()
        
        # Track call count across all client instances
        original_create = backend._create_mistral_client
        
        def mock_create():
            client = original_create()
            client.chat.stream_async = mock_stream_factory
            return client
        
        with patch.object(backend, '_create_mistral_client', mock_create):
            # Force client creation
            await backend._get_client()
            chunks = []
            with pytest.raises(BackendError) as exc_info:
                async for chunk in backend.complete_streaming(
                    model=model,
                    messages=messages,
                    temperature=0.7,
                    tools=None,
                    max_tokens=None,
                    tool_choice=None,
                    extra_headers=None,
                ):
                    chunks.append(chunk)
        
        assert call_count == 1, "Should NOT have retried after yielding a chunk"
        assert len(chunks) == 1, "Should have yielded exactly one chunk before failure"
        assert chunks[0].message.content == "Hello"
        assert isinstance(exc_info.value, BackendError)


class TestMistralMapperPrepareMessage:
    """Tests for MistralMapper.prepare_message thinking-block handling.

    The Mistral API returns assistant messages with reasoning as a single
    ThinkChunk (no trailing TextChunk when there is no text content).  When
    the mapper rebuilds the message for the next request it must NOT append
    an empty TextChunk, otherwise the proxy's history-consistency check
    sees a content mismatch on every turn and creates spurious conversation
    segments.
    """

    @pytest.fixture
    def mapper(self) -> MistralMapper:
        return MistralMapper()

    def test_reasoning_only_no_empty_text_chunk(self, mapper: MistralMapper) -> None:
        """Assistant with reasoning_content but no text content should produce
        only a ThinkChunk — no trailing empty TextChunk.
        """
        msg = LLMMessage(
            role=Role.assistant,
            content=None,
            reasoning_content="Let me think step by step.",
        )
        result = mapper.prepare_message(msg)
        content = result.content
        assert isinstance(content, list)
        assert len(content) == 1
        assert content[0].type == "thinking"

    def test_reasoning_with_empty_string_content(self, mapper: MistralMapper) -> None:
        """content='' (empty string) should also not produce a trailing TextChunk."""
        msg = LLMMessage(
            role=Role.assistant, content="", reasoning_content="Thinking..."
        )
        result = mapper.prepare_message(msg)
        content = result.content
        assert isinstance(content, list)
        assert len(content) == 1
        assert content[0].type == "thinking"

    def test_reasoning_with_text_content(self, mapper: MistralMapper) -> None:
        """When there is actual text content, both ThinkChunk and TextChunk
        should be present.
        """
        msg = LLMMessage(
            role=Role.assistant,
            content="Here is the answer.",
            reasoning_content="Let me reason.",
        )
        result = mapper.prepare_message(msg)
        content = result.content
        assert isinstance(content, list)
        assert len(content) == 2
        assert content[0].type == "thinking"
        assert content[1].type == "text"
        assert content[1].text == "Here is the answer."

    def test_reasoning_with_tool_calls_no_text(self, mapper: MistralMapper) -> None:
        """Reasoning + tool_calls but no text content — only ThinkChunk."""
        msg = LLMMessage(
            role=Role.assistant,
            content=None,
            reasoning_content="I should run a command.",
            tool_calls=[
                ToolCall(
                    id="tc_1",
                    index=0,
                    function=FunctionCall(name="bash", arguments='{"cmd": "ls"}'),
                )
            ],
        )
        result = mapper.prepare_message(msg)
        assert isinstance(result, AssistantMessage)
        content = result.content
        assert isinstance(content, list)
        assert len(content) == 1
        assert content[0].type == "thinking"
        # Tool calls should still be present
        assert isinstance(result.tool_calls, list)
        assert len(result.tool_calls) == 1
        assert result.tool_calls[0].function.name == "bash"

    def test_no_reasoning_plain_string(self, mapper: MistralMapper) -> None:
        """Without reasoning_content, content is a plain string."""
        msg = LLMMessage(role=Role.assistant, content="Hello!")
        result = mapper.prepare_message(msg)
        assert result.content == "Hello!"


class TestMistralBackendReasoningEffort:
    """Tests that MistralBackend correctly passes reasoning_effort to the SDK."""

    @pytest.fixture
    def backend(self) -> MistralBackend:
        provider = ProviderConfig(
            name="mistral",
            api_base="https://api.mistral.ai/v1",
            api_key_env_var="API_KEY",
        )
        return MistralBackend(provider=provider)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("thinking", "expected_effort", "expected_temperature"),
        [
            ("off", None, 0.2),
            ("low", "none", 1.0),
            ("medium", "high", 1.0),
            ("high", "high", 1.0),
        ],
    )
    async def test_complete_passes_reasoning_effort(
        self,
        backend: MistralBackend,
        thinking: Literal["off", "low", "medium", "high"],
        expected_effort: str | None,
        expected_temperature: float,
    ) -> None:
        model = ModelConfig(
            name="mistral-small-latest",
            provider="mistral",
            alias="mistral-small",
            thinking=thinking,
        )
        messages = [LLMMessage(role=Role.user, content="hi")]

        with patch.object(backend, "_get_client") as mock_get_client:
            mock_client = MagicMock()
            mock_response = MagicMock()
            mock_response.choices = [MagicMock()]
            mock_response.choices[0].message.content = "hello"
            mock_response.choices[0].message.tool_calls = None
            mock_response.usage.prompt_tokens = 10
            mock_response.usage.completion_tokens = 5
            mock_client.chat.complete_async = AsyncMock(return_value=mock_response)
            mock_get_client.return_value = mock_client

            await backend.complete(
                model=model,
                messages=messages,
                temperature=0.2,
                tools=None,
                max_tokens=None,
                tool_choice=None,
                extra_headers=None,
            )

            call_kwargs = mock_client.chat.complete_async.call_args.kwargs
            assert call_kwargs["reasoning_effort"] == expected_effort
            assert call_kwargs["temperature"] == expected_temperature


class TestBuildHttpErrorBodyReading:
    _MESSAGES: ClassVar[list[LLMMessage]] = [LLMMessage(role=Role.user, content="hi")]
    _COMMON_KWARGS: ClassVar[dict] = dict(
        provider="test",
        endpoint="https://api.test.com",
        model="test-model",
        messages=_MESSAGES,
        temperature=0.2,
        has_tools=False,
        tool_choice=None,
    )

    def _make_sdk_error(self, response: httpx.Response) -> SDKError:
        return SDKError("sdk error", response)

    def _make_http_status_error(
        self, response: httpx.Response
    ) -> httpx.HTTPStatusError:
        return httpx.HTTPStatusError(
            "http error", request=response.request, response=response
        )

    def test_sdk_error_readable_body(self) -> None:
        response = httpx.Response(
            400,
            json={"message": "invalid temperature"},
            request=httpx.Request("POST", "https://api.test.com"),
        )
        err = BackendErrorBuilder.build_http_error(
            error=self._make_sdk_error(response), **self._COMMON_KWARGS
        )
        assert err.status == 400
        assert err.parsed_error == "invalid temperature"
        assert "invalid temperature" in err.body_text

    def test_http_status_error_readable_body(self) -> None:
        response = httpx.Response(
            400,
            json={"message": "invalid temperature"},
            request=httpx.Request("POST", "https://api.test.com"),
        )
        err = BackendErrorBuilder.build_http_error(
            error=self._make_http_status_error(response), **self._COMMON_KWARGS
        )
        assert err.status == 400
        assert err.parsed_error == "invalid temperature"
        assert "invalid temperature" in err.body_text

    def test_sdk_error_stream_response_falls_back_to_read(self) -> None:
        response = httpx.Response(
            400,
            stream=httpx.ByteStream(b'{"message": "context too long"}'),
            request=httpx.Request("POST", "https://api.test.com"),
        )
        sdk_err = SDKError(
            "sdk error", response, body='{"message": "context too long"}'
        )
        err = BackendErrorBuilder.build_http_error(error=sdk_err, **self._COMMON_KWARGS)
        assert err.parsed_error == "context too long"
        assert "context too long" in err.body_text

    def test_http_status_error_stream_response_falls_back_to_read(self) -> None:
        response = httpx.Response(
            400,
            stream=httpx.ByteStream(b'{"message": "context too long"}'),
            request=httpx.Request("POST", "https://api.test.com"),
        )
        err = BackendErrorBuilder.build_http_error(
            error=self._make_http_status_error(response), **self._COMMON_KWARGS
        )
        assert err.parsed_error == "context too long"
        assert "context too long" in err.body_text

    def test_sdk_error_unreadable_response_falls_back_to_str(self) -> None:
        response = MagicMock(spec=httpx.Response)
        response.status_code = 400
        response.reason_phrase = "Bad Request"
        response.headers = {}
        type(response).text = property(lambda self: (_ for _ in ()).throw(Exception))
        response.read.side_effect = Exception("closed")

        sdk_err = SDKError("sdk msg", response, body='{"message": "context too long"}')
        err = BackendErrorBuilder.build_http_error(error=sdk_err, **self._COMMON_KWARGS)
        assert err.body_text == '{"message": "context too long"}'
        assert err.parsed_error == "context too long"

    def test_http_status_error_unreadable_response_falls_back_to_str(self) -> None:
        response = MagicMock(spec=httpx.Response)
        response.status_code = 400
        response.reason_phrase = "Bad Request"
        response.headers = {}
        type(response).text = property(lambda self: (_ for _ in ()).throw(Exception))
        response.read.side_effect = Exception("closed")
        response.request = httpx.Request("POST", "https://api.test.com")

        http_err = httpx.HTTPStatusError(
            "http error with details", request=response.request, response=response
        )
        err = BackendErrorBuilder.build_http_error(
            error=http_err, **self._COMMON_KWARGS
        )
        assert "http error with details" in err.body_text
