"""Приёмка в Electron с изолированным временным профилем."""
import argparse
import subprocess
from pathlib import Path
import pymupdf as pdf
from launcher import main, ROOT, OLLAMA, ready
from test_mvp import RESULTS, PLATE, STEP, verify_file

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["live","offline"], default="live", nargs="?")
    mode = parser.parse_args().mode
    if mode == "offline" and ready(OLLAMA+"/api/version"):
        raise SystemExit("Для теста offline нужен свободный порт Ollama.")
    def test_window(profile, env):
        with pdf.open(ROOT/"examples"/"plate-120x70.pdf") as doc:
            doc[0].get_pixmap(matrix=pdf.Matrix(2,2)).save(Path(profile)/"raster-plate.png")
        subprocess.run(["node",str(ROOT/"desktop"/"check-ui.cjs"),mode,profile],cwd=ROOT,env=env,check=True)
    main(window_runner=test_window,start_model=(mode=="live"))
    if mode == "live":
        for name,expected in [("plate-120x70",PLATE),("step-80x50",STEP)]:
            verify_file((RESULTS/(name+"-ui.dxf")).read_bytes(),*expected)
            print(f"{name}: скачанный из Electron DXF проверен по независимому эталону.")
