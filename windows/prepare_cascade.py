"""Build the pinned upstream Studio frontend and worker into runtime/cascade."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "runtime/cascade"
WASM_SHA256 = "cecef84e04dee37e11e2edf824746647194346dcc930022b995888d234727edb"


def copy(source, name):
    target = DEST / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.map", "*.gif"))
    else:
        shutil.copy2(source, target)


def prepare(checkout, deps):
    studio = checkout / "packages/cascade-studio"
    core = checkout / "packages/cascade-core"
    wasm = deps / "opencascade.js/dist/cascadestudio.wasm"
    if hashlib.sha256(wasm.read_bytes()).hexdigest() != WASM_SHA256:
        raise ValueError("Unexpected OpenCascade WASM version")
    copy(wasm, "cascadestudio.wasm")
    command = ["node", str(deps/"esbuild/bin/esbuild"), "--bundle", "--minify", "--keep-names",
               "--format=esm", "--target=es2022", "--define:ESBUILD=true",
               "--external:fs", "--external:path", "--external:os", "--external:module", "--external:worker_threads"]
    env = dict(os.environ, NODE_PATH=str(deps))
    subprocess.run([*command, str(core/"src/worker/CascadeWorker.js"), "--loader:.wasm=file",
                    "--outfile="+str(DEST/"cascade-worker.js")], env=env, check=True)
    shim = str(studio/"scripts/node-shims.cjs")
    subprocess.run([*command, str(studio/"src/main.js"), "--alias:cascade-core="+str(core/"src/index.js"),
                    "--alias:openscad-parser="+str(studio/"lib/openscad-parser/openscad-parser.js"),
                    *["--alias:"+name+"="+shim for name in ("fs","path","os")],
                    "--outfile="+str(DEST/"main.js")], env=env, check=True)
    script = (studio/"scripts/build.cjs").read_text(encoding="utf-8")
    index = script.split("`<!DOCTYPE html>",1)[1].split("`);",1)[0]
    (DEST/"index.html").write_text("<!DOCTYPE html>"+index,encoding="utf-8")
    for name in ("manifest.webmanifest","css/main.css","lib/dockview-core/dockview.css",
                 "textures/dullFrontLitMetal.png","icon"):
        copy(studio/name,name)
    # Cascade requests three font aliases. All use its bundled open Roboto face.
    for font in ("Roboto","Papyrus","Consolas"):
        copy(core/"fonts/Roboto.ttf",f"fonts/{font}.ttf")
    copy(deps/"monaco-editor/min","monaco-editor/min")
    copy(deps/"opencascade.js/dist/cascadestudio.d.ts","typedefs/cascadestudio.d.ts")
    copy(deps/"@types/three/index.d.ts","typedefs/three.d.ts")
    copy(core/"types/StandardLibraryIntellisense.ts","typedefs/StandardLibraryIntellisense.ts")
    copy(checkout/"LICENSE","licenses/CascadeStudio.txt")
    for package in ("opencascade.js","three","monaco-editor","fflate","openscad-parser","opentype.js","potpack"):
        for file in (deps/package).iterdir():
            if file.is_file() and file.name.lower().startswith(("license","copying","thirdpartynotices")):
                copy(file,"licenses/"+package+"-"+file.name+".txt")
    for name in ("Tweakpane-LICENSE.txt","Dockview-LICENSE.txt","LICENSE_LGPL_21.txt","OCCT_LGPL_EXCEPTION.txt"):
        copy(ROOT/"notices"/name,"licenses/"+name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("checkout", type=Path)
    parser.add_argument("--dependencies", type=Path, help="Preinstalled node_modules from the same package lock")
    args = parser.parse_args()
    prepare(args.checkout.resolve(), (args.dependencies or args.checkout/"node_modules").resolve())
