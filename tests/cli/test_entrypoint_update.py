from __future__ import annotations

from argparse import Namespace

import pytest

from vibe.cli import entrypoint


def test_main_routes_vibe_update_to_interactive_update(monkeypatch) -> None:
    args = Namespace(
        workdir=None,
        update=False,
        prompt=None,
        initial_prompt="update",
    )
    called: list[str] = []

    monkeypatch.setattr(entrypoint, "parse_arguments", lambda: args)
    monkeypatch.setattr(
        entrypoint,
        "run_interactive_update",
        lambda *, cwd: called.append(str(cwd)) or True,
    )

    with pytest.raises(SystemExit) as exc_info:
        entrypoint.main()

    assert exc_info.value.code == 0
    assert called
