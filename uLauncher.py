"""uRestaurant local launcher and repeatable QA runner. Python standard library only."""
import argparse
import datetime
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from uqa_reports import compact, diagnostic, failure_detail, latest_report, load_report, publish_report, ISSUE_URL
from uqa_update import update_checkout
from uAudioPack import import_pack, load_local, sync_github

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


def run_qa(mode, emit=print, on_report=None):
    folder = REPORTS / ("qa-" + stamp())
    folder.mkdir(parents=True, exist_ok=False)
    py = qa_python()
    node = shutil.which("node")
    checks = [
        ("game", [py, "tests/test_game.py"]),
        ("http", [py, "tests/test_http.py"]),
        ("javascript", [node, "--check", "web/app.js"] if node else None),
        ("reports", [py, "tests/test_reports.py"]),
    ]
    if mode == "full":
        checks += [("browser", [py, "tests/test_browser.py"]),
                   ("reconnect", [py, "tests/test_reconnect.py"])]
    summary = {"schema": 2, "version": VERSION, "mode": mode, "checks": []}
    try:
        summary["commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, timeout=5,
            stderr=subprocess.DEVNULL, encoding="utf-8").strip()
    except (OSError, subprocess.SubprocessError):
        summary["commit"] = None
    emit(f"uQA | uRestaurant {VERSION} | {mode}")
    for name, command in checks:
        start = time.monotonic()
        emit(f"=== {name.upper()} ===")
        code = None
        timed_out = False
        missing = command is None
        try:
            if command is None:
                output = "Required tool missing: node"
            else:
                result = subprocess.run(command, cwd=ROOT, env=ENV,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        encoding="utf-8", errors="replace", timeout=120)
                code, output = result.returncode, result.stdout
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            raw = exc.stdout or ""
            output = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw) + "\nTIMEOUT: 120 seconds"
        except OSError as exc:
            missing = True
            output = str(exc)
        status = "PASS" if code == 0 else "FAIL"
        (folder / (name + ".log")).write_text(output, encoding="utf-8")
        check = {"name": name, "status": status, "exit_code": code,
                 "seconds": round(time.monotonic() - start, 3),
                 "diagnostic": diagnostic(status, output, timed_out, missing)}
        count = re.search(r"Ran (\d+) tests? in ", output)
        if name in ("game", "reports") and count:
            check["tests"] = int(count.group(1))
        if status != "PASS":
            check.update(failure_detail(name, output))
        summary["checks"].append(check)
        emit(output.rstrip())
        emit(f"=== {name.upper()} {status} ===")
    summary["status"] = "PASS" if all(c["status"] == "PASS" for c in summary["checks"]) else "FAIL"
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    emit(f"=== UQA {summary['status']} ===")
    (folder / "compact.txt").write_text(compact(summary), encoding="utf-8")
    emit(f"Report: {folder}")
    if on_report:
        on_report(folder)
    return summary["status"] == "PASS"


def gui():
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog

    root = tk.Tk()
    root.title(f"uRestaurant {VERSION} | uLauncher")
    root.geometry("940x650")
    root.minsize(690, 480)
    messages = queue.Queue()
    server = None
    busy = False
    ready_deadline = 0
    report_folder = latest_report(REPORTS)
    settings_path = REPORTS / "launcher-settings.json"
    try:
        settings = json.loads(settings_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    auto_publish = tk.BooleanVar(value=settings.get("auto_publish") is True)
    lan = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Сервер остановлен")
    qa_status = tk.StringVar(value="uQA: ожидание")
    report_status = tk.StringVar(value="Отчёт: сохранён локально" if report_folder else "Отчёт: нет")
    audio_status = tk.StringVar(value="Звуки: 12/12" if load_local(ROOT) else "Звуки: стандартные (импортируйте ZIP)")
    body = ttk.Frame(root, padding=12)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=f"uRestaurant {VERSION}", font=("Segoe UI", 19, "bold")).pack(anchor="w")
    ttk.Label(body, textvariable=status).pack(anchor="w", pady=(5, 0))
    ttk.Label(body, textvariable=qa_status).pack(anchor="w")
    ttk.Label(body, textvariable=report_status).pack(anchor="w")
    ttk.Label(body, textvariable=audio_status).pack(anchor="w")
    row = ttk.Frame(body)
    row.pack(fill="x", pady=8)
    qa_row = ttk.Frame(body)
    qa_row.pack(fill="x", pady=(0, 8))
    report_row = ttk.Frame(body)
    report_row.pack(fill="x", pady=(0, 8))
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
        update_button.configure(state="disabled" if busy or running else "normal")
        audio_button.configure(state="disabled" if busy or running else "normal")
        audio_sync_button.configure(state="disabled" if busy or running else "normal")
        copy_button.configure(state="normal" if report_folder and not busy else "disabled")
        publish_button.configure(state="normal" if report_folder and not busy else "disabled")
        auto_button.configure(state="disabled" if busy else "normal")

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
        auto = auto_publish.get()
        def worker():
            def completed(folder):
                messages.put(("report", folder))
                if auto:
                    try:
                        result = publish_report(folder)
                    except Exception:
                        result = "REPORT_ERROR"
                    messages.put(("publication", result))
            try:
                passed = run_qa(mode, lambda line: messages.put(("log", line)), completed)
            except Exception as exc:
                messages.put(("log", str(exc)))
                passed = False
            messages.put(("done", passed))
        threading.Thread(target=worker, daemon=True).start()

    def toggle_auto():
        if auto_publish.get():
            if not messagebox.askyesno("GitHub — публичный журнал",
                    "Автоматически публиковать краткие отчёты будущих тестов в публичном Issue #2? Полные журналы и данные игроков останутся на ПК."):
                auto_publish.set(False)
        try:
            REPORTS.mkdir(parents=True, exist_ok=True)
            settings_path.write_text(json.dumps({"auto_publish": auto_publish.get()}), encoding="utf-8")
        except OSError as exc:
            auto_publish.set(False)
            messagebox.showerror("Настройки", str(exc))

    def copy_report():
        if not report_folder:
            return
        try:
            text = load_report(report_folder)
            root.clipboard_clear()
            root.clipboard_append(text)
            report_status.set("Отчёт: скопирован")
        except (OSError, ValueError, TypeError) as exc:
            messagebox.showerror("Отчёт", str(exc))

    def send_report():
        nonlocal busy
        if busy or not report_folder:
            return
        if not messagebox.askyesno("GitHub — публичный журнал",
                "Опубликовать последний краткий отчёт в Issue #2?"):
            return
        folder = report_folder
        busy = True
        refresh()
        def worker():
            try:
                result = publish_report(folder)
            except Exception:
                result = "REPORT_ERROR"
            messages.put(("publication", result))
            messages.put(("idle", None))
        threading.Thread(target=worker, daemon=True).start()

    def start_update():
        nonlocal busy
        if busy or (server is not None and server.poll() is None):
            return
        try:
            with socket.create_connection(("127.0.0.1", 8766), timeout=0.3):
                messagebox.showwarning("Обновление", "Остановите другой сервер на порту 8766.")
                return
        except OSError:
            pass
        busy = True
        status.set("Проверка обновлений…")
        refresh()
        def worker():
            try:
                changed = update_checkout(ROOT, lambda line: messages.put(("log", line)))
                messages.put(("update", "restart" if changed else "current"))
            except Exception as exc:
                messages.put(("log", str(exc)))
                messages.put(("update", "failed"))
        threading.Thread(target=worker, daemon=True).start()

    def sync_audio():
        nonlocal busy
        if busy or (server is not None and server.poll() is None):
            return
        if load_local(ROOT):
            audio_status.set("Звуки: 12/12")
            return
        busy = True
        audio_status.set("Звуки: загрузка из GitHub…")
        refresh()
        def worker():
            try:
                result = sync_github(ROOT)
            except Exception:
                result = "SYNC_FAILED"
            messages.put(("audio_sync", result))
        threading.Thread(target=worker, daemon=True).start()

    def choose_audio():
        if busy or (server is not None and server.poll() is None):
            return
        name = "uRestaurant_Audio_1.0.zip"
        candidates = [Path.home() / "Downloads" / name, Path(r"E:\!CODE_CLUB\uAudio") / name, ROOT / name]
        found = next((p for p in candidates if p.is_file()), None)
        if found and messagebox.askyesno("Импорт звуков", "Использовать найденный архив?\n" + str(found)):
            source = found
        else:
            source = filedialog.askopenfilename(title="Выберите uRestaurant_Audio_1.0.zip", filetypes=[("ZIP", "*.zip")])
        if not source:
            return
        try:
            count = import_pack(ROOT, source)
            audio_status.set(f"Звуки: {count}/12")
            log(f"AUDIO IMPORT PASS {count}/12 (local only)")
        except Exception as exc:
            messagebox.showerror("Импорт звуков", str(exc))

    def open_reports():
        REPORTS.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(REPORTS))
        else:
            webbrowser.open(REPORTS.as_uri())

    def pump():
        nonlocal busy, server, report_folder
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind == "log":
                    log(value)
                elif kind == "report":
                    report_folder = value
                    report_status.set("Отчёт: сохранён")
                elif kind == "publication":
                    labels = {"SENT": "GitHub: опубликовано", "ALREADY_SENT": "GitHub: уже опубликовано",
                              "UNKNOWN_TIMEOUT": "GitHub: ответ не получен; проверьте Issue #2"}
                    report_status.set(labels.get(value, "GitHub: " + value + " (отчёт сохранён локально)"))
                    log(report_status.get())
                elif kind == "update":
                    busy = False
                    if value == "restart":
                        try:
                            subprocess.Popen([sys.executable, str(ROOT / "uLauncher.py")], cwd=ROOT, env=ENV)
                            root.destroy()
                            return
                        except OSError as exc:
                            log(str(exc))
                            status.set("Обновлено. Откройте START-LAUNCHER.cmd снова.")
                            root.destroy()
                            return
                    status.set("Обновлений нет" if value == "current" else "Обновление не выполнено — см. журнал")
                    refresh()
                    if value == "current" and not load_local(ROOT):
                        sync_audio()
                elif kind == "audio_sync":
                    busy = False
                    if value in ("LOCAL", "DOWNLOADED"):
                        audio_status.set("Звуки: 12/12 · готовы")
                    else:
                        audio_status.set("Звуки: стандартные · GitHub недоступен")
                    log("AUDIO SYNC: " + value)
                    refresh()
                elif kind == "idle":
                    busy = False
                    refresh()
                elif kind == "done":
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
    update_button = ttk.Button(row, text="Обновить всё", command=start_update)
    update_button.pack(side="left", padx=5)
    quick_button = ttk.Button(qa_row, text="uQA · быстрый", command=lambda: start_qa("quick"))
    quick_button.pack(side="left", padx=(0, 5))
    full_button = ttk.Button(qa_row, text="uQA · полный", command=lambda: start_qa("full"))
    full_button.pack(side="left", padx=5)
    ttk.Button(qa_row, text="Папка отчётов", command=open_reports).pack(side="left", padx=5)
    audio_button = ttk.Button(qa_row, text="Импортировать звуки", command=choose_audio)
    audio_button.pack(side="left", padx=5)
    audio_sync_button = ttk.Button(qa_row, text="Звуки из GitHub", command=sync_audio)
    audio_sync_button.pack(side="left", padx=5)
    copy_button = ttk.Button(report_row, text="Копировать отчёт", command=copy_report)
    copy_button.pack(side="left", padx=(0, 5))
    publish_button = ttk.Button(report_row, text="Отправить в GitHub", command=send_report)
    publish_button.pack(side="left", padx=5)
    auto_button = ttk.Checkbutton(report_row, text="Автоотправка (публично)", variable=auto_publish, command=toggle_auto)
    auto_button.pack(side="left", padx=5)
    ttk.Button(report_row, text="Журнал GitHub", command=lambda: webbrowser.open(ISSUE_URL)).pack(side="left", padx=5)
    ttk.Label(body, text="Полные логи остаются на ПК. Обновление игры и лаунчера — при остановленном сервере.", wraplength=850).pack(anchor="w", pady=(8, 0))
    root.protocol("WM_DELETE_WINDOW", close)
    refresh()
    root.after(100, pump)
    if not load_local(ROOT):
        root.after(250, sync_audio)
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qa", choices=["quick", "full"])
    args = parser.parse_args()
    if args.qa:
        sys.exit(0 if run_qa(args.qa) else 1)
    gui()
