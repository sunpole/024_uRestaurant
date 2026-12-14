"""Fast-forward only updater for the current trusted uRestaurant Git branch."""
import json
import os
from pathlib import Path
import re
import subprocess

ORIGIN = "https://github.com/sunpole/024_uRestaurant.git"


def update_checkout(root, emit=print, phase=lambda label: None):
    root = Path(root).resolve()
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
    def git(*args, timeout=30):
        result = subprocess.run(
            ["git", "-c", "credential.helper=", "-c",
             "credential.helper=!gh auth git-credential", *args],
            cwd=root, env=env, encoding="utf-8", errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
        if result.returncode:
            raise RuntimeError(f"Git {args[0]} failed ({result.returncode}):\n{result.stderr.strip()}")
        return result.stdout.strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != root:
        raise RuntimeError("Not the project Git root")
    if git("remote", "get-url", "origin") not in (ORIGIN, ORIGIN[:-4]):
        raise RuntimeError("Unexpected origin: update refused")
    branch = git("branch", "--show-current")
    if branch != "main" and not re.fullmatch(r"develop/[A-Za-z0-9._/-]+", branch):
        raise RuntimeError("Unsupported or detached branch")
    if git("status", "--porcelain"):
        raise RuntimeError("Local changes: update refused")
    before = git("rev-parse", "HEAD")
    emit(f"UPDATE | {branch} | {before[:8]}")
    phase("Проверка и загрузка файлов из GitHub…")
    git("fetch", "--no-tags", "origin", f"refs/heads/{branch}:refs/remotes/origin/{branch}", timeout=90)
    target = git("rev-parse", f"refs/remotes/origin/{branch}")
    if before == target:
        phase("Файлы актуальны")
        emit("UPDATE: already up to date")
        return False
    git("merge-base", "--is-ancestor", before, target)
    phase("Проверка загруженных файлов…")
    # Validate incoming launcher source without executing it.
    manifest = json.loads(git("show", f"{target}:version.json"))
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", manifest["version"]):
        raise RuntimeError("Invalid version manifest")
    for path in ("uLauncher.py", "uqa_reports.py", "uqa_update.py", "server.py"):
        compile(git("show", f"{target}:{path}"), path, "exec")
    if git("status", "--porcelain") or git("rev-parse", "HEAD") != before or git("branch", "--show-current") != branch:
        raise RuntimeError("Checkout changed during update")
    phase("Установка обновления…")
    git("merge", "--ff-only", "--no-overwrite-ignore", target)
    if git("rev-parse", "HEAD") != target:
        raise RuntimeError("Unexpected update result")
    emit(f"UPDATE: {before[:8]} -> {target[:8]} | {manifest['version']}")
    return True
