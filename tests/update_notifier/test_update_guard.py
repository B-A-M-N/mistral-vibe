from __future__ import annotations

from pathlib import Path

from vibe.cli.update_notifier.guard import (
    GitUpdateGuard,
    LocalChange,
    PreflightReport,
    RestoreIssue,
    UpdateSession,
)


def test_guard_option_two_updates_cleanly_and_reports_saved_paths(
    monkeypatch, tmp_path: Path
) -> None:
    outputs: list[str] = []
    moved_targets: list[str] = []

    monkeypatch.setattr(GitUpdateGuard, "_detect_repo_root", lambda self: tmp_path)
    monkeypatch.setattr(
        GitUpdateGuard, "_resolve_target_ref", lambda self: "upstream/main"
    )
    monkeypatch.setattr(
        GitUpdateGuard,
        "_collect_local_changes",
        lambda self: [
            LocalChange(path="vibe/core/agent_loop.py", status="modified")
        ],
    )

    session = UpdateSession(
        session_id="2026-04-23T21-00-00Z",
        session_dir=tmp_path / "session",
        stash_ref="stash@{0}",
        stash_label="vibe-update-backup:2026-04-23T21-00-00Z",
        backup_ref="refs/vibe-update-backups/2026-04-23T21-00-00Z",
        target_ref="upstream/main",
        original_head="abc123def456",
    )
    monkeypatch.setattr(
        GitUpdateGuard, "_create_session", lambda self, **_: session
    )
    monkeypatch.setattr(
        GitUpdateGuard,
        "_run_preflight",
        lambda self, **_: PreflightReport(
            issues=[
                RestoreIssue(
                    kind="patch_conflict",
                    path="vibe/core/agent_loop.py",
                    message=(
                        "Your local changes in vibe/core/agent_loop.py would conflict with the updated version."
                    ),
                )
            ],
            problematic_files=["vibe/core/agent_loop.py"],
        ),
    )
    monkeypatch.setattr(
        GitUpdateGuard,
        "_move_live_tree_to_target",
        lambda self, target_ref: moved_targets.append(target_ref),
    )
    monkeypatch.setattr(
        GitUpdateGuard,
        "_restore_original_worktree",
        lambda self, session: None,
    )

    guard = GitUpdateGuard(
        cwd=tmp_path,
        input_fn=lambda _: "",
        output_fn=outputs.append,
    )

    assert guard.run() is True
    assert moved_targets == ["upstream/main"]
    rendered = "\n".join(outputs)
    assert "Updated cleanly to upstream/main without restoring local changes." in rendered
    assert "stash: vibe-update-backup:2026-04-23T21-00-00Z" in rendered
    assert "backup ref: refs/vibe-update-backups/2026-04-23T21-00-00Z" in rendered
    assert "session: " in rendered
    assert "Files to repair:" in rendered
    assert "- vibe/core/agent_loop.py" in rendered
