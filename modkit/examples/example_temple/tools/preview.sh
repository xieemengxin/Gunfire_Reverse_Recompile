#!/bin/bash
# 渲染预览图到 modkit/dev/build/example_temple/preview/（不入库）
HERE="$(cd "$(dirname "$0")" && pwd)"
M="$HERE/../maps/temple"
OUT="$HERE/../../../dev/build/example_temple/preview"
mkdir -p "$OUT"
BL="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
"$BL" -b --python "$HERE/render.py" -- --tex "$M/textures" --out "$OUT/temple" --map "$M/map.json" --res "${RES:-1600}" \
  --views "${VIEWS:-top;p:20,35,110,30,3,40;p:160,32,110,30,3,40;p:90,30,100,30,3,40}" "$M"/visual/*.gfvm
# 碰撞体俯视图（低蓝高红）
"$BL" -b --python "$HERE/render.py" -- --collision --tex "$M/textures" --out "$OUT/collision" --map "$M/map.json" --res "${RES:-1600}" --views "top" 2>&1 | grep -E "RENDER|rror"
