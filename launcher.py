"""Окно приложения и жизненный цикл его локальных процессов."""
import os
import socket
import subprocess
import sys
import time
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
PORT = 8517
URL = f"http://127.0.0.1:{PORT}"
OLLAMA = "http://127.0.0.1:11434"
HIDDEN = subprocess.CREATE_NO_WINDOW


def ready(url):
    try:
        return httpx.get(url,timeout=1,trust_env=False).status_code == 200
    except httpx.HTTPError:
        return False


def wait_ready(url, process):
    for _ in range(120):
        if process.poll() is not None:
            break
        if ready(url):
            return
        time.sleep(0.25)
    raise RuntimeError(f"Сервер не запустился: {url}. См. runtime/launcher.log.")


def run_window(profile, env):
    desktop = ROOT/"desktop"
    electron = desktop/"node_modules"/"electron"/"dist"/"electron.exe"
    if not electron.exists():
        raise RuntimeError("Не найден локальный runtime Electron. См. README.md.")
    subprocess.run([str(electron),f"--user-data-dir={profile}",str(desktop)],cwd=ROOT,env=env,check=True)


def main(window_runner=run_window, start_model=True):
    runtime = ROOT/"runtime"
    runtime.mkdir(exist_ok=True)
    data = Path(os.environ.get("DRAWING_DXF_DATA", runtime))
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", OLLAMA_HOST="127.0.0.1:11434",
               OLLAMA_NO_CLOUD="1", OLLAMA_MODELS=os.environ.get("OLLAMA_MODELS") or str(runtime/"models"))
    servers = []
    with (data/"launcher.log").open("a",encoding="utf-8") as log:
        def spawn(command, output=log):
            p = subprocess.Popen(command,cwd=ROOT,env=env,stdout=output,stderr=output,creationflags=HIDDEN)
            servers.append(p)
            return p
        try:
            with socket.socket() as sock:
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                sock.bind(("127.0.0.1",PORT))
            if start_model and not ready(OLLAMA+"/api/version"):
                exe = runtime/"ollama"/"ollama.exe"
                if not exe.exists():
                    raise RuntimeError("Не найден переносимый runtime/ollama/ollama.exe.")
                wait_ready(OLLAMA+"/api/version",spawn([str(exe),"serve"],subprocess.DEVNULL))
            wait_ready(URL+"/_stcore/health",spawn([sys.executable,"-m","streamlit","run","app.py",
                                                    "--server.address=127.0.0.1",f"--server.port={PORT}"]))
            env.pop("ELECTRON_RUN_AS_NODE",None)
            print("Закройте окно Electron для остановки его серверов.",flush=True)
            with tempfile.TemporaryDirectory(prefix="window-",dir=runtime,ignore_cleanup_errors=True) as profile:
                window_runner(profile,env)
        finally:
            for proc in reversed(servers):
                if proc.poll() is None:
                    subprocess.run(["taskkill","/PID",str(proc.pid),"/T","/F"],creationflags=HIDDEN,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    proc.wait(timeout=15)


if __name__ == "__main__":
    try:
        main()
    except (OSError,RuntimeError) as error:
        sys.exit(f"Ошибка запуска. {error}")
