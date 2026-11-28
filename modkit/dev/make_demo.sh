#!/bin/bash
# 打出可直接解压到游戏根目录的 demo 包：BepInEx（本仓库构建）+ GFMod 加载器 + 示例 mod。
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=dev/dist/gfmod-demo
rm -rf "$OUT" "$OUT.zip" && mkdir -p "$OUT"
cp -R dev/dist/BepInEx-Unity.IL2CPP-win-x64/. "$OUT"/
loader/build.sh >/dev/null
cp -R loader/out/. "$OUT/BepInEx"/
sdk/gfmod build examples/example_gun -o examples/build >/dev/null
sdk/gfmod install examples/build/example_gun "$OUT" >/dev/null
(cd dev/dist && zip -q -r gfmod-demo.zip gfmod-demo)
echo "$PWD/$OUT.zip"
