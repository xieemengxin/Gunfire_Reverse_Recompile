#!/bin/bash
# 构建加载器并打成可部署目录 out/plugins/GFMod.Loader（dll + bootstrap.b64 + runtime/gfmod/*.pyc）。
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
OUT=out/plugins/GFMod.Loader
# 平台规格：从权威定义重新生成 sdk/gfmod_sdk/data/platform_spec.json 与 Spec.g.cs（都入库；有变化时打印"已更新"，记得一起提交）
(cd ../sdk && python3 -m gfmod_sdk.spec_export)
rm -rf out && mkdir -p "$OUT/runtime"
dotnet build -c Release -v q -o "$OUT" 2>&1 | grep -E " error |rror\(s\)" || true
rm -f "$OUT"/*.pdb "$OUT"/*.deps.json
test -f "$OUT/GFMod.Loader.dll"
python3 "$ROOT/tools/make_exec_payload.py" --src ../runtime/bootstrap.py --dfile gfmod_bootstrap.py --out "$OUT/bootstrap.b64" >/dev/null
python3 "$ROOT/tools/m1logic_compile_custom_pyc.py" --src ../runtime/gfmod --out "$OUT/runtime/gfmod" --dfile-prefix gfmod/ --quiet
find out -type f | sort
