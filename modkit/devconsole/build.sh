#!/bin/bash
# 构建开发控制台插件，打成可部署目录 out/plugins/GFMod.DevConsole（dll + python36.dll + vcruntime140.dll + pylib/）。
# 依赖主加载器的 dll（先建 ../loader）。普通玩家分发 mod 不带这个目录；gfmod install-devtools 才安装。
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(cd ../.. && pwd)"
test -f ../loader/out/plugins/GFMod.Loader/GFMod.Loader.dll || ../loader/build.sh >/dev/null
OUT=out/plugins/GFMod.DevConsole
rm -rf out && mkdir -p "$OUT"
dotnet build -c Release -v q -o "$OUT" 2>&1 | grep -E " error |rror\(s\)" || true
rm -f "$OUT"/*.pdb "$OUT"/*.deps.json "$OUT"/GFMod.Loader.dll
test -f "$OUT/GFMod.DevConsole.dll"
(cd ../sdk && python3 -m gfmod_sdk.devtools --stage "$OLDPWD/$OUT")
find out -type f | sort
