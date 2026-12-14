"""Browser regression: offline action queue and lost acknowledgement after commit."""
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

with tempfile.TemporaryDirectory() as td:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, str(ROOT / "server.py"), "--host", "127.0.0.1",
         "--port", str(port), "--db", str(Path(td) / "test.db")],
        stdout=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                with urllib.request.urlopen(url + "/api/version", timeout=1):
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("Test server did not start")

        with sync_playwright() as pw:
            options = {"executable_path": "/usr/bin/chromium"} if Path("/usr/bin/chromium").exists() else {}
            browser = pw.chromium.launch(headless=True, **options)
            context = browser.new_context(viewport={"width": 1200, "height": 675})
            observer_context = browser.new_context(viewport={"width": 844, "height": 390}, has_touch=True, is_mobile=True)
            page = context.new_page()
            observer = observer_context.new_page()
            for tab, name in [(page, "TestCook"), (observer, "TestObserver")]:
                tab.goto(url)
                tab.locator("#name").fill(name)
                tab.locator("#joinForm button[type=submit]").click()
                tab.wait_for_selector("#join", state="hidden")

            page.locator('[data-action="next_shift"]').click()
            page.wait_for_selector(".customer.hint")
            page.locator(".customer:not([disabled])").first.click()
            page.wait_for_selector(".table.selected")
            page.wait_for_selector('.bin.hint .ingredient[data-ingredient="bun"]')

            # Observer remains online, including while the cook has no network.
            token = observer.evaluate("localStorage.getItem('ur-token-v4')")
            def snapshot():
                response = observer_context.request.get(url + "/api/state", headers={"X-Player-Token": token})
                assert response.ok
                return response.json()

            before = snapshot()
            order = next(o for o in before["orders"] if o["owner"] and o["owner"] != before["me"])
            oid = order["id"]
            assert order["stack"] == [], order["stack"]
            points = {}
            recipe = ["bun", "sauce", "patty", "bun"]
            for ingredient in set(recipe):
                button = page.locator(f'#ingredients .ingredient[data-ingredient="{ingredient}"]')
                button.wait_for(state="visible")
                box = button.bounding_box()
                assert box, f"Missing ingredient button: {ingredient}"
                points[ingredient] = (box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)

            context.set_offline(True)
            try:
                for ingredient in recipe:
                    page.mouse.click(*points[ingredient])
                page.wait_for_function(
                    "document.querySelector('#status').textContent.includes('команда сохранена')",
                    timeout=10000,
                )
                during = snapshot()
                assert next(o for o in during["orders"] if o["id"] == oid)["stack"] == []
                assert during["completed"] == before["completed"]
            finally:
                context.set_offline(False)

            page.wait_for_function("document.querySelectorAll('#recipe .step.done').length === 4", timeout=12000)
            recovered = snapshot()
            assert next(o for o in recovered["orders"] if o["id"] == oid)["stack"] == recipe
            print("PASS offline queue: 4/4 actions recovered in exact order", flush=True)

            # Lose only the first HTTP response, AFTER the server applied the submit.
            # The next attempt must carry the same ID and leave the ledger unchanged.
            attempts = []
            committed = []
            def lose_first_ack(route):
                data = route.request.post_data_json
                if data.get("action") != "submit":
                    route.continue_()
                    return
                attempts.append(data.get("request_id"))
                if len(attempts) == 1:
                    response = route.fetch()
                    assert response.status == 200
                    committed.append(response.json()["state"])
                    route.abort("connectionreset")
                else:
                    route.continue_()

            page.route("**/api/action", lose_first_ack)
            page.locator('[data-action="submit"]').click()
            page.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1')", timeout=12000)
            observer.wait_for_function("document.querySelector('#summary').textContent.includes('✓ 1')")
            after = snapshot()
            assert len(attempts) == 2 and attempts[0] and attempts[0] == attempts[1], attempts
            assert len(committed) == 1
            assert committed[0]["completed"] == after["completed"] == before["completed"] + 1
            assert committed[0]["money"] == after["money"]
            assert after["money"] > before["money"]
            assert all(o["id"] != oid for o in after["orders"])
            print("PASS lost ACK: same request ID, exactly one completion and payment", flush=True)
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
