#!/bin/bash
# 拳师第一人称手臂：外部来源（动画师做好的骨骼动画 / 用户的网格）。由 build_arms.sh 在带 --fbx / --mesh / --emit-build 时转过来，也可以直接跑。
#
#   build_arms.sh --fbx <动作.fbx> [--mesh <网格.fbx>|script] [--build <描述.json>] [--fill-missing script]
#   build_arms.sh --mesh <网格.fbx> [--build <描述.json>]              动作全用脚本版，只换网格
#   build_arms.sh --emit-build <描述.json> [--career N] [--texture <贴图>]   写一份构建描述模板（作者改 take 名、网格名、材质）
# 其它选项：--dest <目录>（取回的包放哪；默认工作目录 modkit/dev/build/pugilist_arms/external/，不入库）  --fresh（重导技能手参考）
#           --skip-unity（只做到 FBX + 描述）
# 约定、动画师清单、导出参数：modkit/docs/hero_animation.md。网格 / 动作缺省来源：没有 --fbx 时动作是脚本版；没有 --mesh 时网格取动作 FBX 里的。
# 步骤：0. gfmod export hand 101（已有就复用）  1. 脚本版贴图（描述引用 pugilist_arms_c.png 时用）  2. Blender arms_external.py
#       3–6 与 build_arms.sh 相同：Unity GFModHeroHandBuild、取回、arms_check.py、arms_sheet.py 联系表。
# 远端工程默认 G:\gfmod_unity\hero_hand_ext（与脚本版的 hero_hand_proj 分开，避免抢同一个工程）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MODKIT="$(cd "$HERE/../../.." && pwd)"
HOST="${GFMOD_UNITY_HOST:-CFT-Win}"
SMB="${GFMOD_UNITY_SMB:-/Volumes/192.168.100.249/gfmod_unity}"
WIN="${GFMOD_UNITY_WIN:-G:\\gfmod_unity}"
UNITY_EXE="${GFMOD_UNITY_EXE:-G:\\Program Files\\Unity\\Editor\\Unity.exe}"
PROJ="${GFMOD_HAND_EXT_PROJ:-hero_hand_ext}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
PY="${PYTHON:-python3}"
WORK="$MODKIT/dev/build/pugilist_arms"
REF="$WORK/ref_hand101"
OUT="$WORK/external"
DEST=""

FBX=""; MESH=""; BUILD=""; FILL=""; EMIT=""; FRESH=0; UNITY=1; CAREER=540; TEXTURE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --fbx) FBX="$2"; shift ;;
    --mesh) MESH="$2"; shift ;;
    --build) BUILD="$2"; shift ;;
    --fill-missing) FILL="$2"; shift ;;
    --emit-build) EMIT="$2"; shift ;;
    --dest) DEST="$2"; shift ;;
    --career) CAREER="$2"; shift ;;
    --texture) TEXTURE="$2"; shift ;;
    --fresh) FRESH=1 ;;
    --skip-unity) UNITY=0 ;;
    *) echo "未知参数 $1"; sed -n '2,13p' "$0"; exit 2 ;;
  esac
  shift
done

if [ "$FRESH" = 1 ] || [ ! -f "$REF/skeleton.json" ]; then
  rm -rf "$REF"
  echo "== 0. gfmod export hand 101"
  "$MODKIT/sdk/gfmod" export hand 101 -o "$REF"
fi

if [ -n "$EMIT" ]; then
  mkdir -p "$(dirname "$EMIT")"; EMIT="$(cd "$(dirname "$EMIT")" && pwd)/$(basename "$EMIT")"
  T=(); [ -z "$TEXTURE" ] || T=(--texture "$TEXTURE")
  (cd "$HERE" && "$PY" arms_build.py template "$REF" -o "$EMIT" --career "$CAREER" ${T[@]+"${T[@]}"})
  exit 0
fi
[ -n "$FBX" ] || [ -n "$MESH" ] || { sed -n '2,13p' "$0"; exit 2; }

# 外部素材当不可信数据：拷进单独的目录，Blender 用 --factory-startup --disable-autoexec 读
IN="$OUT/input"
rm -rf "$OUT"; DEST="${DEST:-$OUT}"; mkdir -p "$IN" "$DEST"
ARGS=()
if [ -n "$FBX" ]; then cp "$FBX" "$IN/anim.fbx"; ARGS+=(--fbx "$IN/anim.fbx"); fi
if [ -n "$MESH" ]; then
  if [ "$MESH" = script ]; then ARGS+=(--mesh script)
  elif [ -n "$FBX" ] && [ "$(cd "$(dirname "$MESH")" && pwd)/$(basename "$MESH")" = "$(cd "$(dirname "$FBX")" && pwd)/$(basename "$FBX")" ]; then ARGS+=(--mesh "$IN/anim.fbx")
  else cp "$MESH" "$IN/mesh.fbx"; ARGS+=(--mesh "$IN/mesh.fbx"); fi
fi
if [ -n "$BUILD" ]; then
  # 描述与它引用的贴图（相对描述目录）一起拷
  BDIR="$(cd "$(dirname "$BUILD")" && pwd)"
  mkdir -p "$IN/build"; cp "$BUILD" "$IN/build/build.json"
  "$PY" - "$BDIR" "$IN/build" <<'PY'
import json, os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
d = json.load(open(os.path.join(dst, "build.json"), encoding="utf-8"))
mats = d.get("materials") or ([d["material"]] if d.get("material") else [])
for md in mats:
    for slot, p in (md.get("textures") or {}).items():
        f = p if os.path.isabs(p) else os.path.join(src, p)
        if os.path.exists(f):
            shutil.copyfile(f, os.path.join(dst, os.path.basename(p)))
            md["textures"][slot] = os.path.basename(p)
for i, p in enumerate(d.get("shader_sources") or []):
    f = p if os.path.isabs(p) else os.path.join(src, p)
    if os.path.exists(f):
        shutil.copyfile(f, os.path.join(dst, os.path.basename(p)))
        d["shader_sources"][i] = os.path.basename(p)
json.dump(d, open(os.path.join(dst, "build.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY
  ARGS+=(--build "$IN/build/build.json")
fi
[ -z "$FILL" ] || ARGS+=(--fill-missing "$FILL")

echo "== 1. 脚本版贴图（描述引用 pugilist_arms_c.png / _e.png 时用）"
(cd "$HERE" && "$PY" arms_textures.py "$OUT/pugilist_arms_c.png" --emission "$OUT/pugilist_arms_e.png")

echo "== 2. Blender（arms_external.py）"
"$BLENDER" -b --factory-startup --disable-autoexec -P "$HERE/arms_external.py" -- "$REF" "$OUT" "${ARGS[@]}" --career "$CAREER" \
  > "$OUT/blender.log" 2>&1 || true
grep -E "^ARMS|Error|Traceback|不一致|缺|不存在|没有|之外" "$OUT/blender.log" | grep -v "^ARMS state" || true
DESC="$(ls "$OUT"/*_build.json 2>/dev/null | head -1)"
[ -n "$DESC" ] && grep -q "^ARMS done" "$OUT/blender.log" || { echo "Blender 没有产出（看 $OUT/blender.log）"; exit 1; }
NAME="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["bundle"])' "$DESC")"
# 材质贴图转成游戏角色 shader 的槽（金属 / 粗糙 / 遮蔽 / 自发光 -> 打包贴图 _OcclusionMap；规则 material_rules.json 的 packed_map）
PYTHONPATH="$MODKIT/assets${PYTHONPATH:+:$PYTHONPATH}" "$PY" -m gfassets.pbr convert "$DESC"
TEX=($("$PY" -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); m=d.get("materials") or [d["material"]]; print(" ".join(sorted({t for x in m for t in x.get("textures", {}).values()} | set(d.get("shader_sources", [])))))' "$DESC"))
[ "$UNITY" = 1 ] || { echo "FBX 与描述：$OUT"; exit 0; }

SRC_REL="Assets/GFModHand/$NAME/Source"
echo "== 3. Unity（${HOST}:${WIN}\\${PROJ}）"
rsync -a --delete --exclude Library --exclude Temp --exclude Logs --exclude obj --exclude /Assets/GFModHand \
  "$MODKIT/unity/GFModAssets/" "$SMB/$PROJ/"
rm -rf "$SMB/$PROJ/Assets/GFModHand/$NAME"
mkdir -p "$SMB/$PROJ/$SRC_REL"
cp "$OUT/$NAME.fbx" "$DESC" "$REF/skeleton.json" "$SMB/$PROJ/$SRC_REL/"
for t in "${TEX[@]}"; do cp "$OUT/$t" "$SMB/$PROJ/$SRC_REL/"; done
J="ext_$NAME"
rm -f "$SMB/out_$J/$NAME.bundle"
ssh -o BatchMode=yes "$HOST" "\"$UNITY_EXE\" -batchmode -nographics -quit -projectPath $WIN\\$PROJ -executeMethod GFModHeroHandBuild.Run -gfmodHandJson $SRC_REL/$(basename "$DESC") -gfmodOut $WIN\\out_$J -logFile $WIN\\$J.log" || true
ULOG="$(ssh -o BatchMode=yes "$HOST" "type $WIN\\$J.log" || true)"
echo "$ULOG" | grep -E "GFModHeroHandBuild (OK|FAILED)|error CS|WARN" || true
echo "$ULOG" | grep -q "GFModHeroHandBuild OK" || { echo "Unity 构建失败，看 $WIN\\$J.log"; exit 1; }
sleep 2

echo "== 4. 取回资源包"
cp "$SMB/out_$J/$NAME.bundle" "$DEST/$NAME.bundle"
chmod 644 "$DEST/$NAME.bundle"
cp "$SMB/out_$J/${NAME}_build_log.txt" "$SMB/out_$J/${NAME}_manifest.json" "$OUT/"
ls -la "$DEST/$NAME.bundle"

echo "== 5. 核对"
(cd "$HERE" && "$PY" arms_check.py "$DEST/$NAME.bundle" "$OUT/${NAME}_truth.json" --model-dir "$HERE/../assets/pugilist")

echo "== 6. 联系表"
(cd "$HERE" && "$PY" arms_sheet.py bundle "$DEST/$NAME.bundle" "$WORK/sheets_external")
echo "包：$DEST/$NAME.bundle（拷进模型目录、在 model.json 里登记为 \"optional\": true 的一项才会被用上，见 modkit/docs/hero_animation.md）"
