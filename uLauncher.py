"""uRestaurant local launcher and repeatable QA runner. Python standard library only."""
import argparse
import datetime
import json
import os
from pathlib import Path
import queue
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
REPORTS = ROOT / "reports" / "local"
VERSION = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"]
URL = "http://127.0.0.1:8766/"
ENV = dict(os.environ, PYTHONUTF8="1", PYTHONUNBUFFERED="1")


def qa_python():
    if os.name == "nt" and os.environ.get("LOCALAPPDATA"):
        existing = Path(os.environ["LOCALAPPDATA"]) / "uRestaurant" / "qa-venv" / "Scripts" / "python.exe"
        if existing.is_file():
            return str(existing)
    return sys.executable


def stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def run_qa(mode, emit=print):
    folder = REPORTS / ("qa-" + stamp())
    folder.mkdir(parents=True, exist_ok=False)
    py = qa_python()
    node = shutil.which("node")
    checks = [
        ("game", [py, "tests/test_game.py"]),
        ("http", [py, "tests/test_http.py"]),
        ("javascript", [node, "--check", "web/app.js"] if node else None),
    ]
    if mode == "full":
        checks += [("browser", [py, "tests/test_browser.py"]),
                   ("reconnect", [py, "tests/test_reconnect.py"])]
    summary = {"version": VERSION, "mode": mode, "checks": []}
    try:
        summary["commit"] = subprocess.check_output(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, timeout=5,
            stderr=subprocess.DEVNULL, encoding="utf-8").strip()
    except (OSError, subprocess.SubprocessError):
        summary["commit"] = None
    emit(f"uQA | uRestaurant {VERSION} | {mode}")
    for name, command in checks:
        start = time.monotonic()
        emit(f"=== {name.upper()} ===")
        code = None
        try:
            if command is None:
                output = "Required tool missing: node"
            else:
                result = subprocess.run(command, cwd=ROOT, env=ENV,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        encoding="utf-8", errors="replace", timeout=120)
                code, output = result.returncode, result.stdout
        except subprocess.TimeoutExpired as exc:
            raw = exc.stdout or ""
            output = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw) + "\nTIMEOUT: 120 seconds"
        except OSError as exc:
            output = str(exc)
        status = "PASS" if code == 0 else "FAIL"
        (folder / (name + ".log")).write_text(output, encoding="utf-8")
        summary["checks"].append({"name": name, "status": status, "exit_code": code,
                                  "seconds": round(time.monotonic() - start, 3)})
        emit(output.rstrip())
        emit(f"=== {name.upper()} {status} ===")
    summary["status"] = "PASS" if all(c["status"] == "PASS" for c in summary["checks"]) else "FAIL"
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    emit(f"=== UQA {summary['status']} ===")
    emit(f"Report: {folder}")
    return summary["status"] == "PASS"


def gui():
    import tkinter as tk
    from tkinter import ttk, messagebox

    root = tk.Tk()
    root.title(f"uRestaurant {VERSION} | uLauncher")
    root.geometry("860x590")
    root.minsize(690, 480)
    messages = queue.Queue()
    server = None
    busy = False
    ready_deadline = 0
    lan = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Сервер остановлен")
    qa_status = tk.StringVar(value="uQA: ожидание")
    body = ttk.Frame(root, padding=12)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=f"uRestaurant {VERSION}", font=("Segoe UI", 19, "bold")).pack(anchor="w")
    ttk.Label(body, textvariable=status).pack(anchor="w", pady=(5, 0))
    ttk.Label(body, textvariable=qa_status).pack(anchor="w")
    row = ttk.Frame(body)
    row.pack(fill="x", pady=8)
    qa_row = ttk.Frame(body)
    qa_row.pack(fill="x", pady=(0, 8))
    console_frame = ttk.Frame(body)
    console_frame.pack(fill="both", expand=True)
    console = tk.Text(console_frame, wrap="word", state="disabled", font=("Consolas", 10))
    scroll = ttk.Scrollbar(console_frame, command=console.yview)
    console.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    console.pack(side="left", fill="both", expand=True)

    def log(text):
        console.configure(state="normal")
        console.insert("end", str(text) + "\n")
        console.see("end")
        console.configure(state="disabled")

    def refresh():
        running = server is not None and server.poll() is None
        start_button.configure(state="disabled" if running or busy else "normal")
        stop_button.configure(state="normal" if running else "disabled")
        quick_button.configure(state="disabled" if busy else "normal")
        full_button.configure(state="disabled" if busy else "normal")

    def wait_ready():
        if server is None or server.poll() is not None:
            status.set("Сервер не запустился — см. журнал")
            refresh()
            return
        try:
            with urllib.request.urlopen(URL + "api/version", timeout=0.25) as response:
                remote = json.load(response)["version"]
            if remote != VERSION:
                raise RuntimeError("Номер версии сервера не совпадает")
            status.set("Сервер запущен | " + URL)
            webbrowser.open(URL)
        except (OSError, ValueError, KeyError, RuntimeError):
            if time.monotonic() < ready_deadline:
                root.after(350, wait_ready)
            else:
                status.set("Сервер не подтвердил готовность — см. журнал")
                refresh()

    def start_game():
        nonlocal server, ready_deadline
        if busy or (server is not None and server.poll() is None):
            return
        try:
            with socket.create_connection(("127.0.0.1", 8766), timeout=0.3):
                messagebox.showwarning("Порт занят", "На порту 8766 уже работает процесс. Лаунчер его не остановит. Остановите прежний сервер вручную.")
                return
        except OSError:
            pass
        REPORTS.mkdir(parents=True, exist_ok=True)
        host = "0.0.0.0" if lan.get() else "127.0.0.1"
        path = REPORTS / ("server-" + stamp() + ".log")
        try:
            with path.open("w", encoding="utf-8") as handle:
                server = subprocess.Popen([sys.executable, "-u", str(ROOT / "server.py"),
                                           "--host", host], cwd=ROOT, env=ENV,
                                          stdout=handle, stderr=subprocess.STDOUT)
        except OSError as exc:
            messagebox.showerror("Ошибка запуска", str(exc))
            return
        log(f"Server log: {path}")
        status.set("Запуск сервера…")
        ready_deadline = time.monotonic() + 10
        refresh()
        root.after(200, wait_ready)

    def stop_game():
        nonlocal server
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        server = None
        status.set("Сервер остановлен")
        refresh()

    def start_qa(mode):
        nonlocal busy
        if busy:
            return
        busy = True
        qa_status.set("uQA: выполняется " + mode)
        refresh()
        def worker():
            try:
                passed = run_qa(mode, lambda line: messages.put(("log", line)))
            except Exception as exc:
                messages.put(("log", str(exc)))
                passed = False
            messages.put(("done", passed))
        threading.Thread(target=worker, daemon=True).start()

    def open_reports():
        REPORTS.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(REPORTS))
        else:
            webbrowser.open(REPORTS.as_uri())

    def pump():
        nonlocal busy, server
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind == "log":
                    log(value)
                else:
                    busy = False
                    qa_status.set("uQA: " + ("PASS" if value else "FAIL — см. отчёт"))
                    refresh()
        except queue.Empty:
            pass
        if server is not None and server.poll() is not None:
            log(f"Server exited: {server.returncode}")
            server = None
            status.set("Сервер остановлен")
            refresh()
        root.after(100, pump)

    def close():
        if busy:
            messagebox.showinfo("uQA", "Дождитесь окончания тестов перед закрытием.")
            return
        if server is not None and server.poll() is None:
            if not messagebox.askyesno("Выход", "Остановить игровой сервер и закрыть лаунчер?"):
                return
            stop_game()
        root.destroy()

    start_button = ttk.Button(row, text="Играть", command=start_game)
    start_button.pack(side="left", padx=(0, 5))
    stop_button = ttk.Button(row, text="Остановить", command=stop_game)
    stop_button.pack(side="left", padx=5)
    ttk.Button(row, text="Открыть игру", command=lambda: webbrowser.open(URL)).pack(side="left", padx=5)
    ttk.Checkbutton(row, text="Доступ из домашней LAN", variable=lan).pack(side="left", padx=8)
    quick_button = ttk.Button(qa_row, text="uQA · быстрый", command=lambda: start_qa("quick"))
    quick_button.pack(side="left", padx=(0, 5))
    full_button = ttk.Button(qa_row, text="uQA · полный", command=lambda: start_qa("full"))
    full_button.pack(side="left", padx=5)
    ttk.Button(qa_row, text="Папка отчётов", command=open_reports).pack(side="left", padx=5)
    ttk.Label(body, text="Тесты используют отдельные временные базы. Отчёты остаются на ПК.", wraplength=800).pack(anchor="w", pady=(8, 0))
    root.protocol("WM_DELETE_WINDOW", close)
    refresh()
    root.after(100, pump)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qa", choices=["quick", "full"])
    args = parser.parse_args()
    if args.qa:
        sys.exit(0 if run_qa(args.qa) else 1)
    gui()
