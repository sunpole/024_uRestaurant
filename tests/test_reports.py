"""Local-only regression tests for compact reports and the fast-forward updater."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uqa_reports as reports
import uqa_update as updater
from uLauncher import primary_state


def summary():
    return {"schema": 2, "version": "0.5.2", "commit": "a" * 40, "mode": "full",
            "status": "PASS", "checks": [{"name": n, "status": "PASS", "seconds": 0.25}
                                        for n in reports.NAMES]}


class Reports(unittest.TestCase):
    def test_compact_is_allowlisted(self):
        data = summary()
        data["token"] = "PRIVATE_TOKEN"
        data["checks"][0].update(output=r"C:\private\profile", diagnostic="PRIVATE_TOKEN", tests=13)
        body = reports.compact(data)
        self.assertIn("RESULT: PASS 6/6", body)
        self.assertIn("tests=13", body)
        self.assertNotIn("PRIVATE_TOKEN", body)
        self.assertNotIn("private", body)

    def test_missing_check_cannot_pass(self):
        data = summary()
        data["checks"].pop(3)
        self.assertIn("RESULT: FAIL 5/6", reports.compact(data))

    def test_legacy_report(self):
        data = summary()
        data.pop("schema")
        data["checks"].pop(3)
        self.assertIn("RESULT: PASS 5/5", reports.compact(data))

    def test_failure_detail_is_allowlisted(self):
        output = 'UQA_STAGE: rapid-clicks\n  File "C:\\private\\tests\\test_browser.py", line 23, in <module>\nTypeError: PRIVATE_TOKEN\n'
        detail = reports.failure_detail("browser", output)
        self.assertEqual(detail, {"line": 23, "exception": "TypeError", "stage": "rapid-clicks"})
        data = summary()
        data["status"] = "FAIL"
        data["checks"][4].update(status="FAIL", **detail)
        body = reports.compact(data)
        self.assertIn("at=test_browser.py:23", body)
        self.assertIn("exception=TypeError", body)
        self.assertIn("stage=rapid-clicks", body)
        self.assertNotIn("PRIVATE_TOKEN", body)
        self.assertNotIn("private", body)

    def test_diagnostics(self):
        self.assertEqual(reports.diagnostic("FAIL", "ModuleNotFoundError: private"), "missing-dependency")
        self.assertEqual(reports.diagnostic("FAIL", "secret", timed_out=True), "timeout")

    def test_publish_only_compact_and_deduplicate(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            data = summary()
            data["raw"] = "PRIVATE_TOKEN"
            (folder / "summary.json").write_text(json.dumps(data), encoding="utf-8")
            (folder / "game.log").write_text("PRIVATE_TOKEN", encoding="utf-8")
            with patch.object(reports.shutil, "which", return_value="gh"), \
                 patch.object(reports.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "url", "")) as run:
                self.assertEqual(reports.publish_report(folder), "SENT")
                args = run.call_args.args[0]
                self.assertEqual(args[:6], ["gh", "issue", "comment", "2", "--repo", reports.REPO])
                self.assertNotIn("PRIVATE_TOKEN", args[-1])
                self.assertEqual(reports.publish_report(folder), "ALREADY_SENT")
                self.assertEqual(run.call_count, 1)

    def test_unknown_timeout_is_not_retried(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "summary.json").write_text(json.dumps(summary()), encoding="utf-8")
            with patch.object(reports.shutil, "which", return_value="gh"), \
                 patch.object(reports.subprocess, "run", side_effect=subprocess.TimeoutExpired("gh", 35)) as run:
                self.assertEqual(reports.publish_report(folder), "UNKNOWN_TIMEOUT")
                self.assertEqual(reports.publish_report(folder), "UNKNOWN_TIMEOUT")
                self.assertEqual(run.call_count, 1)


class LauncherState(unittest.TestCase):
    def test_primary_action(self):
        self.assertEqual(primary_state(False, True, False, True), ("Обновление…", False))
        self.assertEqual(primary_state(False, False, True, False), ("Играть", True))
        self.assertEqual(primary_state(False, False, False, False), ("Проверить снова", True))
        self.assertEqual(primary_state(True, False, True, False), ("Остановить игру", True))
        self.assertEqual(primary_state(False, True, True, False), ("Выполняется операция…", False))


class Update(unittest.TestCase):
    def test_real_local_git_fast_forward_and_refusals(self):
        # A temporary local repository acts as the remote; no internet or live project changes.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            upstream = root / "upstream"
            client = root / "client"
            upstream.mkdir()

            def git(cwd, *args):
                return subprocess.check_output(["git", *args], cwd=cwd,
                                               stderr=subprocess.STDOUT, encoding="utf-8").strip()

            git(upstream, "init", "-b", "main")
            git(upstream, "config", "user.name", "uQA")
            git(upstream, "config", "user.email", "test@example.invalid")
            (upstream / "version.json").write_text('{"version":"0.5.2"}', encoding="utf-8")
            for path in ("uLauncher.py", "uqa_reports.py", "uqa_update.py", "server.py"):
                (upstream / path).write_text("VALUE = 1\n", encoding="utf-8")
            (upstream / ".gitignore").write_text("*.sqlite3\nreports/local/\n", encoding="utf-8")
            git(upstream, "add", ".")
            git(upstream, "commit", "-m", "baseline")
            git(root, "clone", upstream.as_uri(), str(client))
            origin = git(client, "remote", "get-url", "origin")
            db = client / "progress.sqlite3"
            db.write_bytes(b"keep unchanged")
            with patch.object(updater, "ORIGIN", origin):
                self.assertFalse(updater.update_checkout(client, lambda _: None))
                (upstream / "uLauncher.py").write_text("VALUE = 2\n", encoding="utf-8")
                git(upstream, "add", "uLauncher.py")
                git(upstream, "commit", "-m", "update launcher")
                phases = []
                self.assertTrue(updater.update_checkout(client, lambda _: None, phase=phases.append))
                self.assertEqual(len(phases), 3)
                self.assertEqual((client / "uLauncher.py").read_text(), "VALUE = 2\n")
                self.assertEqual(db.read_bytes(), b"keep unchanged")
                (client / "server.py").write_text("LOCAL = 1\n")
                with self.assertRaisesRegex(RuntimeError, "Local changes"):
                    updater.update_checkout(client, lambda _: None)
                git(client, "restore", "server.py")
                before = git(client, "rev-parse", "HEAD")
                (upstream / "uLauncher.py").write_text("invalid python !\n")
                git(upstream, "add", "uLauncher.py")
                git(upstream, "commit", "-m", "invalid update")
                with self.assertRaises(SyntaxError):
                    updater.update_checkout(client, lambda _: None)
                self.assertEqual(git(client, "rev-parse", "HEAD"), before)
            with self.assertRaisesRegex(RuntimeError, "Unexpected origin"):
                updater.update_checkout(client, lambda _: None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
