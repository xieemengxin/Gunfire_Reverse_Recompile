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
# 建筑碰撞检查图：碰撞体（红色线框）叠加在渲染网格上。殿内视角 + 俯视剖面（在地面以上 1.2m 处切开）
OV=(--overlay --tex "$M/textures" --map "$M/map.json" --res "${RES:-1400}")
"$BL" -b --python "$HERE/render.py" -- "${OV[@]}" --out "$OUT/check_hall_inside" --views "c:30,5.2,68.0,30,5.0,76,20;c:21,5.2,72,38,5.0,72,22" "$M"/visual/*.gfvm 2>&1 | grep -E "RENDER|rror"
"$BL" -b --python "$HERE/render.py" -- "${OV[@]}" --out "$OUT/check_hall_section" --cut 4.7 --views "top" "$M"/visual/*.gfvm 2>&1 | grep -E "RENDER|rror"
# 偏殿内、山门门洞
"$BL" -b --python "$HERE/render.py" -- "${OV[@]}" --out "$OUT/check_sidehall_gate" --views "c:10.5,1.7,28.5,10.5,1.6,36,28;c:30,1.7,3.5,30,1.6,12,30" "$M"/visual/*.gfvm 2>&1 | grep -E "RENDER|rror"
