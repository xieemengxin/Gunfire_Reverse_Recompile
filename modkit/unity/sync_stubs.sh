#!/bin/bash
# 把脚本桩生成器的产物同步进 Unity 工程（Assets/GameStubs）。
# 先生成：modkit/unity/stubs/build_dummy.sh && python3 modkit/unity/stubs/gen_stubs.py
# 只同步 .cs；Unity 生成的 .meta 保留（提交进库以固定 GUID）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/../dev/build/stubs/out"
DST="$HERE/GFModAssets/Assets/GameStubs"
[ -d "$SRC" ] || { echo "找不到 $SRC，请先运行 stubs/build_dummy.sh 和 stubs/gen_stubs.py" >&2; exit 1; }
mkdir -p "$DST"
# 删除目标里已不在源里的 .cs（及其 .meta），再拷贝
(cd "$DST" && find . -name '*.cs' | while read -r f; do [ -f "$SRC/$f" ] || { rm -f "$f" "$f.meta"; echo "removed $f"; }; done)
rsync -a --include='*/' --include='*.cs' --exclude='*' "$SRC/" "$DST/"
echo "synced $(find "$DST" -name '*.cs' | wc -l | tr -d ' ') stubs -> $DST"
