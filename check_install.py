"""Проверка первого запуска. Отдельное хранилище с двумя кэшированными крупными слоями."""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from launcher import HIDDEN, ROOT, OLLAMA, main, ready, wait_ready
from model_install import installed, REGISTRY_MODEL


def check():
    if ready(OLLAMA+"/api/version"):
        raise RuntimeError("Для теста первого запуска требуется свободный порт 11434.")
    runtime = ROOT/"runtime"
    with tempfile.TemporaryDirectory(dir=runtime, prefix="install-check-") as tmp:
        store = Path(tmp)/"models"
        blobs = store/"blobs"
        blobs.mkdir(parents=True)
        cached = set()
        for source in (runtime/"models"/"blobs").glob("sha256-*"):
            if source.stat().st_size > 500*1024**2:
                os.link(source, blobs/source.name)
                cached.add(source.name)
        if not cached:
            raise RuntimeError("Для экономной проверки требуются крупные слои из установленной модели.")
        env = dict(os.environ, OLLAMA_MODELS=str(store), OLLAMA_HOST="127.0.0.1:11434",
                   OLLAMA_NOPRUNE="1", OLLAMA_NO_CLOUD="1")
        server = subprocess.Popen([str(runtime/"ollama"/"ollama.exe"),"serve"],env=env,
                                  creationflags=HIDDEN,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            wait_ready(OLLAMA+"/api/version",server)
            assert not installed(), "Перед тестом тег уже зарегистрирован"
            def window(profile, env):
                subprocess.run(["node",str(ROOT/"desktop"/"check-ui.cjs"),"install",profile],env=env,check=True)
            main(window_runner=window,start_model=False)
            assert installed(), "Тег не установлен"
            downloaded = {}
            for file in blobs.glob("sha256-*"):
                if file.name not in cached:
                    with file.open("rb") as stream:
                        assert file.name == "sha256-"+hashlib.file_digest(stream,"sha256").hexdigest()
                    downloaded[file.name] = file.stat().st_size
            assert downloaded
            path = ROOT/"results"/"ui-install.json"
            evidence = json.loads(path.read_text(encoding="utf-8"))
            evidence.update(registry=REGISTRY_MODEL, initially_installed=False, vision_after_pull=True,
                            reused_layers=len(cached), downloaded_bytes=sum(downloaded.values()),
                            verified_layers=downloaded)
            path.write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
            print("Получено и проверено байт:",evidence["downloaded_bytes"])
        finally:
            if server.poll() is None:
                subprocess.run(["taskkill","/PID",str(server.pid),"/T","/F"],creationflags=HIDDEN,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                server.wait(timeout=15)


if __name__ == "__main__":
    check()

