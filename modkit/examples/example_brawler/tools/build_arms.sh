#!/bin/bash
# 拳师（英雄 540）第一人称手臂：一条命令从零重建。说明见同目录 README_arms.md。
#   0. 技能手参考：gfmod export hand 101（骨架描述 / 参考姿态 / Blender 起始脚本；已有则复用，--fresh 重导）
#   1. 贴图（arms_textures.py）
#   2. Blender：骨架、网格、动作 -> FBX + 真值 + 构建描述（arms_blender.py）
#   3. 同步 GFModAssets 工程与素材到装了 Unity 的 Windows 机，批处理 GFModHeroHandBuild.Run
#   4. 取回 pugilist_arms.bundle 到 ../assets/pugilist/
#   5. 离线核对（arms_check.py）  6. 联系表（arms_sheet.py bundle -> dev/build/pugilist_arms/sheets/）
# 外部来源（动画师做好的骨骼动画 / 用户的网格，可与脚本版混用）：带 --fbx / --mesh / --emit-build 时转给 build_arms_external.sh，
#   build_arms.sh --fbx <动作.fbx> [--mesh <网格.fbx>|script] [--build <描述.json>] [--fill-missing script]；说明见 modkit/docs/hero_animation.md。
# 约定（开发机）：Windows 机 ssh 主机名 CFT-Win，G 盘共享挂载在 /Volumes/192.168.100.249，Unity 在 G:\Program Files\Unity\Editor\Unity.exe（2018.4.36f1）。
# 其它环境改下面的环境变量。GFMOD_HAND_PROJ 是远端工程目录名（默认用独立副本 hero_hand_proj，避免和别的批处理抢同一个工程）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
case " $* " in *" --fbx "*|*" --mesh "*|*" --emit-build "*) exec "$HERE/build_arms_external.sh" "$@" ;; esac
MODKIT="$(cd "$HERE/../../.." && pwd)"
HOST="${GFMOD_UNITY_HOST:-CFT-Win}"
SMB="${GFMOD_UNITY_SMB:-/Volumes/192.168.100.249/gfmod_unity}"
WIN="${GFMOD_UNITY_WIN:-G:\\gfmod_unity}"
UNITY_EXE="${GFMOD_UNITY_EXE:-G:\\Program Files\\Unity\\Editor\\Unity.exe}"
PROJ="${GFMOD_HAND_PROJ:-hero_hand_proj}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3}"
WORK="$MODKIT/dev/build/pugilist_arms"
REF="$WORK/ref_hand101"
OUT="$WORK/blender"
DEST="$HERE/../assets/pugilist"
NAME=pugilist_arms
SRC_REL="Assets/GFModHand/$NAME/Source"

if [ "${1:-}" = "--fresh" ] || [ ! -f "$REF/skeleton.json" ]; then
  rm -rf "$REF"
  echo "== 0. gfmod export hand 101"
  "$MODKIT/sdk/gfmod" export hand 101 -o "$REF"
fi
mkdir -p "$OUT" "$DEST"

echo "== 1. 贴图"
(cd "$HERE" && "$PY" arms_textures.py "$OUT/${NAME}_c.png" --emission "$OUT/${NAME}_e.png")

echo "== 2. Blender"
"$BLENDER" -b --factory-startup -P "$HERE/arms_blender.py" -- "$REF" "$OUT" 2>&1 | grep -E "^ARMS|Error|Traceback" || true
[ -f "$OUT/$NAME.fbx" ] && [ "$OUT/$NAME.fbx" -nt "$OUT/${NAME}_c.png" ] || { echo "Blender 没有产出 FBX"; exit 1; }
# 材质贴图转成游戏角色 shader 的槽：自发光贴图 -> 打包贴图 _OcclusionMap 的 B 遮罩（角色 shader 不采样 _EmissionMap）
PYTHONPATH="$MODKIT/assets${PYTHONPATH:+:$PYTHONPATH}" "$PY" -m gfassets.pbr convert "$OUT/${NAME}_build.json"

echo "== 3. Unity（${HOST}:${WIN}\\${PROJ}）"
rsync -a --delete --exclude Library --exclude Temp --exclude Logs --exclude obj --exclude /Assets/GFModHand \
  "$MODKIT/unity/GFModAssets/" "$SMB/$PROJ/"
mkdir -p "$SMB/$PROJ/$SRC_REL"
cp "$OUT/$NAME.fbx" "$OUT/${NAME}_build.json" "$OUT/${NAME}_c.png" "$OUT/${NAME}_e.png" "$REF/skeleton.json" "$SMB/$PROJ/$SRC_REL/"
for f in "$OUT"/*_packed.png; do [ -f "$f" ] && cp "$f" "$SMB/$PROJ/$SRC_REL/"; done
# mod 自带 shader 的源文件（构建描述的 shader_sources，在 tools/shaders/）：随描述进 Unity，原样打进包里
for f in $("$PY" -c 'import json,sys; print(" ".join(json.load(open(sys.argv[1], encoding="utf-8")).get("shader_sources", [])))' "$OUT/${NAME}_build.json"); do
  cp "$HERE/shaders/$f" "$SMB/$PROJ/$SRC_REL/"
done
rm -f "$SMB/out_$NAME/$NAME.bundle"
ssh -o BatchMode=yes "$HOST" "\"$UNITY_EXE\" -batchmode -nographics -quit -projectPath $WIN\\$PROJ -executeMethod GFModHeroHandBuild.Run -gfmodHandJson $SRC_REL/${NAME}_build.json -gfmodOut $WIN\\out_$NAME -logFile $WIN\\$NAME.log" || true
ULOG="$(ssh -o BatchMode=yes "$HOST" "type $WIN\\$NAME.log" || true)"
echo "$ULOG" | grep -E "GFModHeroHandBuild (OK|FAILED)|error CS" || true
echo "$ULOG" | grep -q "GFModHeroHandBuild OK" || { echo "Unity 构建失败，看 $WIN\\$NAME.log"; exit 1; }
sleep 2

echo "== 4. 取回资源包"
cp "$SMB/out_$NAME/$NAME.bundle" "$DEST/$NAME.bundle"
chmod 644 "$DEST/$NAME.bundle"
cp "$SMB/out_$NAME/${NAME}_build_log.txt" "$SMB/out_$NAME/${NAME}_manifest.json" "$OUT/"
ls -la "$DEST/$NAME.bundle"

echo "== 5. 核对"
(cd "$HERE" && "$PY" arms_check.py "$DEST/$NAME.bundle" "$OUT/${NAME}_truth.json" --model-dir "$DEST")

echo "== 6. 联系表"
(cd "$HERE" && "$PY" arms_sheet.py bundle "$DEST/$NAME.bundle" "$WORK/sheets")
