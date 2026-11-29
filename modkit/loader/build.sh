#!/bin/bash
# 构建加载器并打成可部署目录 out/plugins/GFMod.Loader（dll + bootstrap.b64 + runtime/gfmod/*.pyc）。
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
OUT=out/plugins/GFMod.Loader
rm -rf out && mkdir -p "$OUT/runtime"
dotnet build -c Release -v q -o "$OUT" 2>&1 | grep -E " error |rror\(s\)" || true
rm -f "$OUT"/*.pdb "$OUT"/*.deps.json
test -f "$OUT/GFMod.Loader.dll"
python3 "$ROOT/tools/make_exec_payload.py" --src ../runtime/bootstrap.py --dfile gfmod_bootstrap.py --out "$OUT/bootstrap.b64" >/dev/null
python3 "$ROOT/tools/make_exec_payload.py" --src ../runtime/exec_poll.py --dfile gfmod_exec_poll.py --out "$OUT/exec_poll.b64" >/dev/null
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src ../runtime/gfmod --out "$OUT/runtime/gfmod" --dfile-prefix gfmod/ --quiet
find out -type f | sort
