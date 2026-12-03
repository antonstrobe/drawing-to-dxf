"""Отдельный замер живого /api/chat c изображением и показаниями драйвера GPU."""
import json
import subprocess
import threading
import time
from pathlib import Path

import httpx

from test_mvp import read_file, RESULTS
from vision import recognize, MODEL, URL

ROOT = Path(__file__).parent


def gpu_used():
    out = subprocess.check_output(["nvidia-smi","--query-gpu=memory.used","--format=csv,noheader,nounits"],text=True)
    return int(out.splitlines()[0])


def main():
    v = read_file("plate-120x70.pdf")
    samples = [gpu_used()]
    done = threading.Event()
    def sample():
        while not done.wait(0.7):
            samples.append(gpu_used())
    meter = threading.Thread(target=sample,daemon=True)
    meter.start()
    start = time.perf_counter()
    try:
        reading,dims,stats = recognize(v)
    finally:
        done.set()
        meter.join()
    elapsed = time.perf_counter()-start
    exe = ROOT/"runtime"/"ollama"/"ollama.exe"
    cli_ps = subprocess.check_output([str(exe),"ps"],text=True,encoding="utf-8").strip()
    with httpx.Client(base_url=URL,trust_env=False) as c:
        ps = c.get("/api/ps").json()["models"]
        version = c.get("/api/version").json()["version"]
    evidence = {"model":MODEL,"ollama_version":version,"num_ctx":4096,"source":"examples/plate-120x70.pdf",
                "elapsed_seconds":round(elapsed,2),"gpu_baseline_mib":samples[0],
                "gpu_peak_sampled_mib":max(samples),"samples":len(samples),"ollama_ps":cli_ps,
                "allocated_models":[{k:m.get(k) for k in ("name","size","size_vram","context_length","digest")} for m in ps],
                "response_stats":stats,"hypotheses":reading.model_dump()}
    RESULTS.mkdir(exist_ok=True)
    (RESULTS/"vision-live.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in evidence.items() if k != "hypotheses"},ensure_ascii=False))


if __name__ == "__main__":
    main()
