from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from vibe.core.paths import VIBE_HOME

UPDATE_GUARD_ROOT = Path.home() / ".vibe" / "update-guard" / "sessions"
UPDATE_BACKUP_REF_PREFIX = "refs/vibe-update-backups"
TARGET_REF_CANDIDATES = (
    "refs/remotes/upstream/main",
    "upstream/main",
    "refs/remotes/origin/main",
    "origin/main",
)


class UpdateGuardError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class LocalChange:
    path: str
    status: str


@dataclass(frozen=True, slots=True)
class RestoreIssue:
    kind: str
    message: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeCustomization:
    label: str
    source_path: str
    backup_path: str
    kind: str


@dataclass(frozen=True, slots=True)
class UpdateSession:
    session_id: str
    session_dir: Path
    stash_ref: str | None
    stash_label: str | None
    backup_ref: str
    target_ref: str
    original_head: str
    runtime_customizations: list[RuntimeCustomization]


@dataclass(frozen=True, slots=True)
class PreflightReport:
    issues: list[RestoreIssue]
    problematic_files: list[str]
    runtime_customizations: list[RuntimeCustomization]

    @property
    def has_breakages(self) -> bool:
        return bool(self.issues)


def _now_session_id() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H-%M-%SZ")


def _run_command(
    args: list[str],
    *,
    cwd: Path,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        cwd=cwd,
        text=True,
        capture_output=True,
        check=False,
    )
    if check and result.returncode != 0:
        raise UpdateGuardError(result.stderr.strip() or result.stdout.strip() or "Command failed")
    return result


def _run_git(
    repo_root: Path,
    *args: str,
    check: bool = True,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return _run_command(["git", *args], cwd=cwd or repo_root, check=check)


def _run_uv(
    cwd: Path,
    *args: str,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    return _run_command(["uv", "run", *args], cwd=cwd, check=check)


def _status_label(status: str) -> str:
    match status:
        case "??":
            return "new file"
        case "M" | "MM" | "AM" | "RM" | " T":
            return "modified"
        case "A" | "A ":
            return "added"
        case "D" | " D":
            return "deleted"
        case "R" | "R ":
            return "renamed"
        case "U" | "UU":
            return "conflicted"
        case _:
            return "changed"


def _parse_porcelain_status(raw: str) -> list[LocalChange]:
    changes: list[LocalChange] = []
    for line in raw.splitlines():
        if len(line) < 4:
            continue
        status = line[:2]
        path = line[3:]
        changes.append(LocalChange(path=path, status=_status_label(status.strip() or status)))
    return changes


def _has_directory_content(path: Path) -> bool:
    try:
        next(path.iterdir())
    except (StopIteration, FileNotFoundError, NotADirectoryError):
        return False
    return True


def _copy_runtime_path(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, destination, dirs_exist_ok=True)
        return
    shutil.copy2(source, destination)


def _prompt_choice(
    input_fn: Callable[[str], str],
    output_fn: Callable[[str], None],
    *,
    default_choice: str,
) -> str:
    prompt = f"Choose [1-3] (default: {default_choice}): "
    while True:
        raw = input_fn(prompt).strip()
        if not raw:
            return default_choice
        if raw in {"1", "2", "3"}:
            return raw
        output_fn("Enter 1, 2, or 3.")


class GitUpdateGuard:
    def __init__(
        self,
        *,
        cwd: Path,
        input_fn: Callable[[str], str] = input,
        output_fn: Callable[[str], None] = print,
    ) -> None:
        self.cwd = cwd
        self.input_fn = input_fn
        self.output_fn = output_fn
        self.repo_root = self._detect_repo_root()

    def run(self) -> bool:
        target_ref = self._resolve_target_ref()
        local_changes = self._collect_local_changes()
        session = self._create_session(target_ref=target_ref, local_changes=local_changes)

        if not local_changes:
            self._move_live_tree_to_target(target_ref)
            self.output_fn(f"Updated cleanly to {target_ref}.")
            self.output_fn(
                f"Backup ref: {session.backup_ref} ({session.original_head[:12]})"
            )
            self.output_fn(f"Session: {session.session_dir}")
            self._print_runtime_customizations(session.runtime_customizations)
            return True

        report = self._run_preflight(session=session, local_changes=local_changes)
        self._print_preflight(report)

        default_choice = "2" if report.has_breakages else "1"
        choice = _prompt_choice(
            self.input_fn, self.output_fn, default_choice=default_choice
        )
        match choice:
            case "1":
                return self._apply_update_and_restore(session=session)
            case "2":
                return self._apply_update_without_restore(
                    session=session, problematic_files=report.problematic_files
                )
            case _:
                self._restore_original_worktree(session)
                self.output_fn("Update canceled. Your current tree was restored.")
                self.output_fn(f"Saved backup: {session.stash_label}")
                self.output_fn(f"Session: {session.session_dir}")
                self._print_runtime_customizations(session.runtime_customizations)
                return False

    def _detect_repo_root(self) -> Path:
        result = _run_git(self.cwd, "rev-parse", "--show-toplevel")
        return Path(result.stdout.strip())

    def _resolve_target_ref(self) -> str:
        for candidate in TARGET_REF_CANDIDATES:
            result = _run_git(
                self.repo_root, "rev-parse", "--verify", candidate, check=False
            )
            if result.returncode == 0:
                return candidate
        raise UpdateGuardError(
            "Could not find upstream/main or origin/main in this checkout."
        )

    def _collect_local_changes(self) -> list[LocalChange]:
        result = _run_git(
            self.repo_root, "status", "--porcelain=v1", "--untracked-files=all"
        )
        return _parse_porcelain_status(result.stdout)

    def _create_session(
        self, *, target_ref: str, local_changes: list[LocalChange]
    ) -> UpdateSession:
        session_id = _now_session_id()
        session_dir = UPDATE_GUARD_ROOT / session_id
        session_dir.mkdir(parents=True, exist_ok=True)

        original_head = _run_git(self.repo_root, "rev-parse", "HEAD").stdout.strip()
        backup_ref = f"{UPDATE_BACKUP_REF_PREFIX}/{session_id}"
        _run_git(self.repo_root, "update-ref", backup_ref, original_head)

        patch_result = _run_git(
            self.repo_root, "diff", "--binary", "HEAD", check=False
        )
        (session_dir / "local.patch").write_text(patch_result.stdout, encoding="utf-8")
        (session_dir / "changed_files.json").write_text(
            json.dumps(
                [{"path": change.path, "status": change.status} for change in local_changes],
                indent=2,
            ),
            encoding="utf-8",
        )

        stash_ref, stash_label = self._stash_local_changes(session_id)
        runtime_customizations = self._snapshot_runtime_customizations(session_dir)
        manifest = {
            "session_id": session_id,
            "target_ref": target_ref,
            "original_head": original_head,
            "backup_ref": backup_ref,
            "stash_ref": stash_ref,
            "stash_label": stash_label,
            "repo_root": str(self.repo_root),
            "runtime_customizations": [
                {
                    "label": item.label,
                    "source_path": item.source_path,
                    "backup_path": item.backup_path,
                    "kind": item.kind,
                }
                for item in runtime_customizations
            ],
        }
        (session_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )

        return UpdateSession(
            session_id=session_id,
            session_dir=session_dir,
            stash_ref=stash_ref,
            stash_label=stash_label,
            backup_ref=backup_ref,
            target_ref=target_ref,
            original_head=original_head,
            runtime_customizations=runtime_customizations,
        )

    def _collect_runtime_customization_sources(
        self,
    ) -> list[tuple[str, Path, str]]:
        vibe_home = VIBE_HOME.path
        candidates = (
            ("global skills", vibe_home / "skills", "dir"),
            ("global agents", vibe_home / "agents", "dir"),
            ("global prompts", vibe_home / "prompts", "dir"),
            ("global config", vibe_home / "config.toml", "file"),
            ("user AGENTS", vibe_home / "AGENTS.md", "file"),
        )

        sources: list[tuple[str, Path, str]] = []
        for label, source, kind in candidates:
            exists = (
                _has_directory_content(source)
                if kind == "dir"
                else source.is_file()
            )
            if not exists:
                continue
            sources.append((label, source, kind))
        return sources

    def _snapshot_runtime_customizations(
        self, session_dir: Path
    ) -> list[RuntimeCustomization]:
        runtime_root = session_dir / "runtime"
        customizations: list[RuntimeCustomization] = []
        for label, source, kind in self._collect_runtime_customization_sources():

            backup_path = runtime_root / source.name
            _copy_runtime_path(source, backup_path)
            customizations.append(
                RuntimeCustomization(
                    label=label,
                    source_path=str(source),
                    backup_path=str(backup_path),
                    kind=kind,
                )
            )

        (session_dir / "runtime_customizations.json").write_text(
            json.dumps(
                [
                    {
                        "label": item.label,
                        "source_path": item.source_path,
                        "backup_path": item.backup_path,
                        "kind": item.kind,
                    }
                    for item in customizations
                ],
                indent=2,
            ),
            encoding="utf-8",
        )
        return customizations

    def _stash_local_changes(self, session_id: str) -> tuple[str | None, str | None]:
        label = f"vibe-update-backup:{session_id}"
        result = _run_git(
            self.repo_root,
            "stash",
            "push",
            "--include-untracked",
            "--message",
            label,
            check=False,
        )
        if "No local changes to save" in result.stdout:
            return None, None

        list_result = _run_git(
            self.repo_root,
            "stash",
            "list",
            "--format=%gd%x00%s",
            "-1",
        )
        stash_line = list_result.stdout.strip()
        if not stash_line:
            raise UpdateGuardError("Local changes were saved, but the stash could not be found.")

        stash_ref, _, stash_message = stash_line.partition("\x00")
        return stash_ref, stash_message

    def _run_preflight(
        self, *, session: UpdateSession, local_changes: list[LocalChange]
    ) -> PreflightReport:
        python_files = [
            change.path
            for change in local_changes
            if change.path.endswith(".py") and change.status != "deleted"
        ]
        issues: list[RestoreIssue] = []
        problematic_files: list[str] = []

        with tempfile.TemporaryDirectory(prefix="vibe-update-guard-") as temp_dir:
            temp_path = Path(temp_dir)
            _run_git(
                self.repo_root,
                "worktree",
                "add",
                "--detach",
                "--force",
                str(temp_path),
                session.target_ref,
            )
            try:
                if session.stash_ref:
                    apply_result = _run_git(
                        self.repo_root,
                        "stash",
                        "apply",
                        "--index",
                        session.stash_ref,
                        check=False,
                        cwd=temp_path,
                    )
                    if apply_result.returncode != 0:
                        conflict_result = _run_git(
                            self.repo_root,
                            "diff",
                            "--name-only",
                            "--diff-filter=U",
                            check=False,
                            cwd=temp_path,
                        )
                        problematic_files = sorted(
                            path
                            for path in conflict_result.stdout.splitlines()
                            if path.strip()
                        )
                        issues.extend(
                            RestoreIssue(
                                kind="patch_conflict",
                                path=path,
                                message=(
                                    f"Your local changes in {path} would conflict with the updated version."
                                ),
                            )
                            for path in problematic_files
                        )
                        if not issues:
                            issues.append(
                                RestoreIssue(
                                    kind="patch_apply_failed",
                                    message="Git could not restore your local changes into the updated code.",
                                )
                            )
                        return PreflightReport(
                            issues=issues,
                            problematic_files=problematic_files,
                            runtime_customizations=session.runtime_customizations,
                        )

                issues.extend(self._run_restore_checks(temp_path, python_files))
                if not problematic_files:
                    problematic_files = sorted(
                        {
                            issue.path
                            for issue in issues
                            if issue.path is not None and issue.path.strip()
                        }
                    )
                return PreflightReport(
                    issues=issues,
                    problematic_files=problematic_files,
                    runtime_customizations=session.runtime_customizations,
                )
            finally:
                _run_git(
                    self.repo_root,
                    "worktree",
                    "remove",
                    "--force",
                    str(temp_path),
                    check=False,
                )
                shutil.rmtree(temp_path, ignore_errors=True)

    def _run_restore_checks(
        self, temp_path: Path, python_files: list[str]
    ) -> list[RestoreIssue]:
        issues: list[RestoreIssue] = []
        existing_python_files = [
            path for path in python_files if (temp_path / path).is_file()
        ]
        if existing_python_files:
            compile_result = _run_uv(
                temp_path,
                "python",
                "-m",
                "py_compile",
                *existing_python_files,
                check=False,
            )
            if compile_result.returncode != 0:
                first_line = (
                    compile_result.stderr.strip().splitlines()[0]
                    if compile_result.stderr.strip()
                    else "Python syntax validation failed."
                )
                issues.append(
                    RestoreIssue(kind="syntax_error", message=first_line)
                )

        help_result = _run_uv(
            temp_path, "python", "-m", "vibe.cli.entrypoint", "--help", check=False
        )
        if help_result.returncode != 0:
            first_line = (
                help_result.stderr.strip().splitlines()[0]
                if help_result.stderr.strip()
                else "Vibe failed to start after restoring local changes."
            )
            issues.append(RestoreIssue(kind="startup_error", message=first_line))

        return issues

    def _print_preflight(self, report: PreflightReport) -> None:
        if report.has_breakages:
            self.output_fn(
                "Your local changes would not restore cleanly into the updated code."
            )
            self.output_fn("")
            self.output_fn("Detected problems:")
            for issue in report.issues:
                self.output_fn(f"- {issue.message}")
            self._print_runtime_customizations(
                report.runtime_customizations,
                heading="Saved external runtime customizations:",
            )
            self.output_fn("")
            self.output_fn("1. Update and try to merge these local changes anyway")
            self.output_fn("2. Update clean and keep these local changes saved for later")
            self.output_fn("3. Cancel")
            return

        self.output_fn(
            "No breaking changes detected while restoring your local changes into the updated code."
        )
        self._print_runtime_customizations(
            report.runtime_customizations,
            heading="Saved external runtime customizations:",
        )
        self.output_fn("")
        self.output_fn("1. Update and merge these local changes")
        self.output_fn("2. Update clean and keep these local changes saved for later")
        self.output_fn("3. Cancel")

    def _print_runtime_customizations(
        self,
        runtime_customizations: list[RuntimeCustomization],
        *,
        heading: str = "Saved external runtime customizations:",
    ) -> None:
        if not runtime_customizations:
            return

        self.output_fn("")
        self.output_fn(heading)
        for item in runtime_customizations:
            self.output_fn(f"- {item.label}: {item.source_path}")

    def _current_branch_name(self) -> str | None:
        result = _run_git(
            self.repo_root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False
        )
        return result.stdout.strip() or None

    def _move_live_tree_to_target(self, target_ref: str) -> None:
        branch_name = self._current_branch_name()
        if branch_name:
            _run_git(self.repo_root, "checkout", "-B", branch_name, target_ref)
            return
        _run_git(self.repo_root, "switch", "--detach", target_ref)

    def _restore_original_worktree(self, session: UpdateSession) -> None:
        if not session.stash_ref:
            return
        restore_result = _run_git(
            self.repo_root,
            "stash",
            "apply",
            "--index",
            session.stash_ref,
            check=False,
        )
        if restore_result.returncode != 0:
            raise UpdateGuardError(
                "Could not restore your original working tree from the saved stash."
            )

    def _apply_update_and_restore(self, *, session: UpdateSession) -> bool:
        self._move_live_tree_to_target(session.target_ref)
        if session.stash_ref:
            restore_result = _run_git(
                self.repo_root,
                "stash",
                "apply",
                "--index",
                session.stash_ref,
                check=False,
            )
            if restore_result.returncode != 0:
                self.output_fn(
                    f"Failed to restore saved local changes after updating to {session.target_ref}."
                )
                self.output_fn(f"Saved stash: {session.stash_label}")
                self.output_fn(f"Backup ref: {session.backup_ref}")
                self.output_fn(f"Session: {session.session_dir}")
                self._print_runtime_customizations(session.runtime_customizations)
                return False

        self.output_fn(f"Updated to {session.target_ref} and restored your local changes.")
        self.output_fn(f"Saved stash: {session.stash_label}")
        self.output_fn(f"Backup ref: {session.backup_ref}")
        self.output_fn(f"Session: {session.session_dir}")
        self._print_runtime_customizations(session.runtime_customizations)
        return True

    def _apply_update_without_restore(
        self, *, session: UpdateSession, problematic_files: list[str]
    ) -> bool:
        self._move_live_tree_to_target(session.target_ref)
        self.output_fn(
            f"Updated cleanly to {session.target_ref} without restoring local changes."
        )
        self.output_fn("")
        self.output_fn("Saved local changes:")
        if session.stash_label:
            self.output_fn(f"- stash: {session.stash_label}")
        if session.stash_ref:
            self.output_fn(f"- stash ref: {session.stash_ref}")
        self.output_fn(f"- backup ref: {session.backup_ref}")
        self.output_fn(f"- session: {session.session_dir}")
        if session.runtime_customizations:
            self.output_fn("")
            self.output_fn("Saved external runtime customizations:")
            for item in session.runtime_customizations:
                self.output_fn(f"- {item.label}: {item.source_path}")
        if problematic_files:
            self.output_fn("")
            self.output_fn("Files to repair:")
            for path in problematic_files:
                self.output_fn(f"- {path}")
        return True


def run_interactive_update(
    *,
    cwd: Path,
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
) -> bool:
    guard = GitUpdateGuard(cwd=cwd, input_fn=input_fn, output_fn=output_fn)
    return guard.run()


def run_auto_update_if_safe(*, cwd: Path) -> bool:
    guard = GitUpdateGuard(cwd=cwd, input_fn=input, output_fn=lambda _: None)
    if guard._collect_local_changes():
        return False
    if guard._collect_runtime_customization_sources():
        return False

    target_ref = guard._resolve_target_ref()
    session = guard._create_session(target_ref=target_ref, local_changes=[])
    guard._move_live_tree_to_target(target_ref)
    return True
