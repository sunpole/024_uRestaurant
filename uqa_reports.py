"""Allowlisted QA summaries. Never transmit raw logs or machine/player data."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess

REPO = "sunpole/024_uRestaurant"
ISSUE = "2"
ISSUE_URL = f"https://github.com/{REPO}/issues/{ISSUE}"
NAMES = ("game", "http", "javascript", "reports", "browser", "reconnect")
CODES = ("ok", "timeout", "missing-tool", "missing-dependency", "assertion",
         "syntax", "browser-launch", "test-error", "unknown")


def diagnostic(status, output, timed_out=False, missing=False):
    if status == "PASS":
        return "ok"
    if timed_out:
        return "timeout"
    if missing:
        return "missing-tool"
    if "ModuleNotFoundError" in output or "Executable doesn't exist" in output:
        return "missing-dependency"
    if "AssertionError" in output:
        return "assertion"
    if "SyntaxError" in output:
        return "syntax"
    if "BrowserType.launch" in output:
        return "browser-launch"
    return "test-error"



# Only fixed exception names and known test filenames/line numbers may leave the PC.
EXCEPTIONS = ("AssertionError", "TypeError", "ValueError", "KeyError", "AttributeError",
              "IndexError", "RuntimeError", "TimeoutError", "Error", "ModuleNotFoundError",
              "SyntaxError", "ConnectionError", "OSError")
TEST_FILES = {"game": "test_game.py", "http": "test_http.py", "reports": "test_reports.py",
              "browser": "test_browser.py", "reconnect": "test_reconnect.py"}
STAGES = ("startup", "join", "claim", "rapid-clicks", "submit", "pause", "layout", "menu", "rejoin")

def failure_detail(name, output):
    result = {}
    filename = TEST_FILES.get(name)
    if filename:
        pattern = r'File "[^"\r\n]*[\\/]' + re.escape(filename) + r'", line (\d{1,5})'
        locations = re.findall(pattern, output)
        if locations:
            result["line"] = int(locations[-1])
    for line in reversed(output.splitlines()):
        match = re.match(r"^(?:[A-Za-z_][A-Za-z0-9_]*\.)*([A-Za-z_][A-Za-z0-9_]*):", line)
        if match and match.group(1) in EXCEPTIONS:
            result["exception"] = match.group(1)
            break
    if name == "browser":
        stages = re.findall(r"^UQA_STAGE: ([a-z-]+)\s*$", output, re.MULTILINE)
        if stages and stages[-1] in STAGES:
            result["stage"] = stages[-1]
    return result


def compact(summary):
    version = summary.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", version):
        version = "unknown"
    commit = summary.get("commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{7,64}", commit):
        commit = "unknown"
    mode = summary.get("mode")
    mode = mode if mode in ("quick", "full") else "unknown"
    checks = summary.get("checks", [])
    expected = NAMES if mode == "full" else NAMES[:4]
    # Legacy reports have no reports-test entry; never silently upgrade their coverage.
    if mode == "full" and summary.get("schema") != 2:
        expected = ("game", "http", "javascript", "browser", "reconnect")
    elif mode == "quick" and summary.get("schema") != 2:
        expected = NAMES[:3]
    rows = []
    statuses = []
    for name in expected:
        matches = [c for c in checks if c.get("name") == name]
        c = matches[0] if len(matches) == 1 else {}
        status = c.get("status")
        status = status if status in ("PASS", "FAIL") else "MISSING"
        sec = c.get("seconds")
        duration = f"{sec:.2f}s" if type(sec) in (float, int) and math.isfinite(sec) and 0 <= sec <= 3600 else "?"
        code = c.get("diagnostic")
        code = code if code in CODES else ("ok" if status == "PASS" else "unknown")
        detail = ""
        count = c.get("tests")
        if name in ("game", "reports") and type(count) is int and 0 <= count <= 100000:
            detail = f" tests={count}"
        if status != "PASS":
            exception = c.get("exception")
            if exception in EXCEPTIONS:
                detail += f" exception={exception}"
            line = c.get("line")
            if name in TEST_FILES and type(line) is int and 1 <= line <= 99999:
                detail += f" at={TEST_FILES[name]}:{line}"
            stage = c.get("stage")
            if name == "browser" and stage in STAGES:
                detail += f" stage={stage}"
        statuses.append(status)
        rows.append(f"{name}: {status} ({duration}){detail}" + (f" code={code}" if status != "PASS" else ""))
    passed = sum(s == "PASS" for s in statuses)
    overall = "PASS" if passed == len(expected) and summary.get("status") == "PASS" and mode != "unknown" else "FAIL"
    return "\n".join([f"uQA | uRestaurant {version} | {commit} | {mode}",
                      f"RESULT: {overall} {passed}/{len(expected)}", *rows])


def load_report(folder):
    folder = Path(folder)
    summary = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    for check in summary.get("checks", []):
        name = check.get("name")
        if check.get("status") == "FAIL" and name in TEST_FILES:
            try:
                output = (folder / (name + ".log")).read_text(encoding="utf-8", errors="replace")
                check.update(failure_detail(name, output))
            except OSError:
                pass
    return compact(summary)


def latest_report(root):
    root = Path(root)
    if not root.is_dir():
        return None
    return next((p for p in sorted(root.glob("qa-*"), reverse=True)
                 if p.is_dir() and (p / "summary.json").is_file()), None)


def publish_report(folder):
    """Send only regenerated compact text. Return status, not CLI output."""
    folder = Path(folder)
    marker = folder / "github-published.json"
    if marker.is_file():
        state = json.loads(marker.read_text(encoding="utf-8")).get("status")
        return "ALREADY_SENT" if state == "SENT" else "UNKNOWN_TIMEOUT"
    gh = shutil.which("gh")
    if not gh:
        return "GH_NOT_INSTALLED"
    body = load_report(folder)
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1",
               GH_HOST="github.com")
    try:
        result = subprocess.run(
            [gh, "issue", "comment", ISSUE, "--repo", REPO, "--body", body],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace", timeout=35)
    except subprocess.TimeoutExpired:
        marker.write_text(json.dumps({"issue": ISSUE_URL, "status": "UNKNOWN_TIMEOUT"}), encoding="utf-8")
        return "UNKNOWN_TIMEOUT"
    except OSError:
        return "GH_UNAVAILABLE"
    if result.returncode:
        # Keep raw CLI output out of the public issue and clipboard.
        (folder / "github-error.log").write_text(result.stderr, encoding="utf-8")
        return "GH_FAILED"
    marker.write_text(json.dumps({"issue": ISSUE_URL, "status": "SENT"}), encoding="utf-8")
    return "SENT"
