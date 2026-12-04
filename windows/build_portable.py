"""Build a self-extracting Windows x64 executable from the project's locked runtimes."""
import argparse
import hashlib
import importlib.metadata
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
HEADER = 64 * 1024
APP = ("app.py", "preview_panel.py", "raster_preview.py", "hub_preview.py", "hub_review.py", "section_preview.py", "section_review.py", "axonometry.py", "cad.py", "drawing.py", "vision.py", "model_install.py", "launcher.py",
       ".streamlit/config.toml", "desktop/main.cjs", "desktop/studio.cjs", "desktop/package.json",
       "examples/plate-120x70.pdf", "examples/step-80x50.pdf", "examples/unreadable.png",
       "LICENSE", "LICENSE-AGPL-3.0.txt", "NOTICE.md", "notices/Ollama-LICENSE.txt", "notices/CUDA-EULA.txt")


def tree(folder, prefix, excluded=()):
    if not folder.is_dir():
        raise FileNotFoundError(folder)
    for path, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if f not in {"__pycache__", *excluded})
        for name in sorted(files):
            if name.endswith((".pyc", ".pyo")):
                continue
            src = Path(path)/name
            yield src, prefix + "/" + src.relative_to(folder).as_posix()


def payload():
    for name in APP:
        yield ROOT/name, name
    yield from tree(ROOT/"desktop/solid", "desktop/solid")
    yield from tree(ROOT/"runtime/cascade", "runtime/cascade")
    base = Path(sys.base_prefix)
    for name in ("python.exe", "python3.dll", "python312.dll", "vcruntime140.dll",
                 "vcruntime140_1.dll", "LICENSE.txt"):
        yield base/name, "python/"+name
    yield from tree(base/"Lib", "python/Lib", ("site-packages", "test", "tests", "ensurepip", "idlelib"))
    yield from tree(base/"DLLs", "python/DLLs")
    packages = Path(sysconfig.get_paths()["purelib"]).resolve()
    seen = set()
    for requirement in (ROOT/"requirements.txt").read_text(encoding="utf-8-sig").splitlines():
        if not requirement.strip():
            continue
        name, version = requirement.split("==")
        dist = importlib.metadata.distribution(name)
        if dist.version != version:
            raise ValueError(f"{name}: expected {version}, found {dist.version}")
        for item in dist.files or []:
            if item.is_absolute() or any(p in {"..", "tests", "__pycache__"} for p in item.parts):
                continue
            # Image contours use the core bindings. The optional FFmpeg video plugin is unused.
            if name == "opencv-python-headless" and item.name.startswith("opencv_videoio_ffmpeg"):
                continue
            src = packages / item
            if not src.is_relative_to(packages) or src in seen or not src.is_file():
                continue
            if src.suffix in (".pyc",".pyo") or src.name in ("direct_url.json","REQUESTED","INSTALLER"):
                continue
            seen.add(src)
            yield src, "python/Lib/site-packages/" + src.relative_to(packages).as_posix()
    yield from tree(ROOT/"desktop/node_modules/electron/dist", "desktop/node_modules/electron/dist")
    # Keep the original CUDA 13, Vulkan and CPU runners for this Windows x64 build.
    yield from tree(ROOT/"runtime/ollama","runtime/ollama",("cuda_v12",))


def build(output):
    output = output.resolve()
    output.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(prefix="pack-",dir=output.parent) as temp:
        stage = Path(temp)
        target = stage/"DrawingToDXF.exe"
        target.write_bytes(bytes(HEADER))
        with zipfile.ZipFile(target,"a",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
            for src,name in payload():
                archive.write(src,name)
            archive.writestr("python/python312._pth", ".\nLib\nDLLs\nLib/site-packages\n..\nimport site\n")
        print(f"Payload {target.stat().st_size:,} bytes",flush=True)
        with target.open("rb") as f:
            f.seek(HEADER)
            digest = hashlib.file_digest(f,"sha256").hexdigest()
        config = stage/"Payload.cs"
        size = target.stat().st_size - HEADER
        config.write_text(f'internal static class Payload {{ public const long Length = {size}L; '
                          f'public const int Offset = {HEADER}; public const string Hash = "{digest}"; }}',encoding="ascii")
        compiler = Path(os.environ["WINDIR"])/"Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        stub = stage/"stub.exe"
        subprocess.run([str(compiler),"/nologo","/optimize+","/target:winexe","/platform:x64",
                        "/reference:System.IO.Compression.dll","/reference:System.Windows.Forms.dll",
                        "/codepage:65001","/out:"+str(stub),str(ROOT/"windows/Portable.cs"),str(config)],check=True)
        if stub.stat().st_size > HEADER:
            raise ValueError("Bootstrap exceeds reserved PE header")
        with target.open("r+b") as f, stub.open("rb") as source:
            shutil.copyfileobj(source,f)
        target.replace(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output",type=Path)
    if sys.version_info[:2] != (3,12):
        raise SystemExit("Use the locked Python 3.12 x64 build environment.")
    build(parser.parse_args().output)
