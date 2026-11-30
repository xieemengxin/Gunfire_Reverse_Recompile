#!/bin/bash
# 拳师第三人称身体与展示模型资源包（5 个预制体：pugilist_teammate / _body / _show / _show_home / _selecthome）一键重建。
#
#   build_body.sh --basic                 基础版（入库）：脚本生成的原创简易人偶
#                                         -> assets/pugilist/pugilist_body_basic.bundle
#   build_body.sh --ybot <Y Bot.fbx>      Y Bot 版（不入库，见 README_body.md）：mixamo Y Bot 改绑到 Biped 骨架
#                                         -> assets/pugilist/body/pugilist_ybot.bundle
# 选项：--hero-sid N（AniHeroRandomStateCtrl 的 actionSID，默认 0）  --no-render（不渲染预览）  --skip-unity（只做到规格目录）
# 外部动作（覆盖同名 clip，没给的键照旧用模板转换的；两者可以一起给，同一个键只能出现一次；见 modkit/docs/hero_animation.md）：
#   --anim <动作.fbx>     Blender 起始场景（herobody start）里做的动作，每个 clip 键一个 Action
#   --anim-dir <目录>     现成的 .anim（<键>.anim 或 <角色>.<键>.anim，例如 Unity 2018.4 里做的）
#
# 需要：本地游戏资源包索引（python3 modkit/assets/gfassets.py index）、UnityPy、Blender（Y Bot 版与预览）、
# 装了 Unity 2018.4.36f1 的 Windows 机（默认 ssh 主机 CFT-Win、G 盘共享挂在 /Volumes/192.168.100.249）。
# 工作目录 modkit/dev/build/pugilist_body/：<版本>/spec/（构建规格）、renders/<版本>_*.png（预览联系表）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
EX="$(cd "$HERE/.." && pwd)"
MODKIT="$(cd "$EX/../.." && pwd)"
W="${GFMOD_BODY_WORK:-$MODKIT/dev/build/pugilist_body}"
NAME=pugilist
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
HOST="${GFMOD_UNITY_HOST:-CFT-Win}"
SMB="${GFMOD_UNITY_SMB:-/Volumes/192.168.100.249}"         # = Windows 机的 G:\
WIN="${GFMOD_UNITY_WIN:-G:}"
UNITY_EXE="${GFMOD_UNITY_EXE:-G:\\Program Files\\Unity\\Editor\\Unity.exe}"
PROJ="${GFMOD_BODY_PROJ:-gfmod_unity\\hero_body_proj}"       # Unity 工程副本（相对 G:\）
PROJ_SMB="$SMB/${PROJ//\\//}"

VARIANT=""; FBX=""; SID=0; RENDER=1; UNITY=1
ANIM=""; ANIM_DIR=""
while [ $# -gt 0 ]; do
  case "$1" in
    --basic) VARIANT=basic ;;
    --ybot) VARIANT=ybot; FBX="$2"; shift ;;
    --hero-sid) SID="$2"; shift ;;
    --anim) ANIM="$2"; shift ;;
    --anim-dir) ANIM_DIR="$2"; shift ;;
    --no-render) RENDER=0 ;;
    --skip-unity) UNITY=0 ;;
    *) echo "未知参数 $1"; exit 2 ;;
  esac
  shift
done
[ -n "$VARIANT" ] || { sed -n '2,15p' "$0"; exit 2; }
if [ "$VARIANT" = basic ]; then
  OUT_BUNDLE="$EX/assets/pugilist/pugilist_body_basic.bundle"
else
  OUT_BUNDLE="$EX/assets/pugilist/body/pugilist_ybot.bundle"
fi
SPEC="$W/$VARIANT/spec"
export PYTHONPATH="$MODKIT/assets${PYTHONPATH:+:$PYTHONPATH}"

echo "== 1. 模板（110）骨架与布局"
python3 -m gfassets.herobody template -o "$W/template.json" --workdir "$W/tpl_cache"

echo "== 2. 身体规格（${VARIANT}）"
rm -rf "$SPEC"
if [ "$VARIANT" = basic ]; then
  python3 "$HERE/body_mannequin.py" "$W/template.json" "$SPEC" --name "$NAME"
else
  # 第三方素材当不可信数据：拷进单独的目录，Blender 用 --factory-startup 读
  mkdir -p "$W/ybot/input"
  cp "$FBX" "$W/ybot/input/ybot.fbx"
  "$BLENDER" -b --factory-startup -P "$HERE/bl_ybot_rebind.py" -- "$W/ybot/input/ybot.fbx" "$W/template.json" "$SPEC" "$NAME" \
    > "$W/ybot/blender_rebind.log" 2>&1 || { tail -30 "$W/ybot/blender_rebind.log"; exit 1; }
  grep "^ybot:" "$W/ybot/blender_rebind.log"
fi
python3 - "$SPEC" "$W/template.json" "$SID" <<'PY'
import json, os, sys
spec, tpl, sid = sys.argv[1], sys.argv[2], int(sys.argv[3])
b = json.load(open(os.path.join(spec, "body.json"), encoding="utf-8"))
b["heroSid"] = sid
json.dump(b, open(os.path.join(spec, "body.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
t = json.load(open(tpl, encoding="utf-8"))
json.dump({"layout": t["layout"]}, open(os.path.join(spec, "layout.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
PY

echo "== 3. 转换 clip（只搬旋转）${ANIM:+ + 外部动作 FBX}${ANIM_DIR:+ + 外部 .anim 目录}"
# 外部动作当不可信数据：拷进单独的目录；FBX 由 Blender --factory-startup --disable-autoexec 烘焙
AIN="$W/$VARIANT/anim_input"
rm -rf "$AIN"; OV=()
if [ -n "$ANIM" ]; then mkdir -p "$AIN"; cp "$ANIM" "$AIN/anim.fbx"; OV+=(--anim "$AIN/anim.fbx" --blender "$BLENDER"); fi
if [ -n "$ANIM_DIR" ]; then mkdir -p "$AIN/anim_dir"; cp "$ANIM_DIR"/*.anim "$AIN/anim_dir/"; OV+=(--anim-dir "$AIN/anim_dir"); fi
python3 -m gfassets.herobody clips --body "$SPEC/body.json" -o "$SPEC/clips" --workdir "$W/tpl_cache" ${OV[@]+"${OV[@]}"}

# 材质贴图转成游戏角色 shader 的槽（金属 / 粗糙 / 遮蔽 / 自发光 -> 打包贴图 _OcclusionMap；色板贴图原样）
python3 -m gfassets.pbr convert "$SPEC/body.json"

[ "$UNITY" = 1 ] || { echo "规格目录：$SPEC"; exit 0; }
echo "== 4. Unity 打包（${HOST}）"
JOB="pugilist_body_$VARIANT"
mkdir -p "$PROJ_SMB" "$SMB/gfmod_build/$JOB"
rsync -a --exclude Library --exclude Temp --exclude Logs --exclude obj --exclude 'GFModHeroBodyGen*' \
  "$MODKIT/unity/GFModAssets/" "$PROJ_SMB/"
rm -rf "$SMB/gfmod_build/$JOB/spec" "$SMB/gfmod_build/$JOB/out"
rsync -a "$SPEC/" "$SMB/gfmod_build/$JOB/spec/"
BFILE="$(basename "$OUT_BUNDLE")"
LOG="$WIN\\gfmod_build\\$JOB\\unity.log"
ssh -o BatchMode=yes "$HOST" "\"$UNITY_EXE\" -batchmode -nographics -quit -projectPath $WIN\\$PROJ -executeMethod GFModHeroBodyBuild.Run -gfmodBodySpec $WIN\\gfmod_build\\$JOB\\spec -gfmodOut $WIN\\gfmod_build\\$JOB\\out -gfmodName $BFILE -logFile $LOG" || true
sleep 2
if ! grep -q "GFModHeroBodyBuild OK" "$SMB/gfmod_build/$JOB/unity.log"; then
  grep -E "error CS|GFModHeroBodyBuild FAILED|Exception" "$SMB/gfmod_build/$JOB/unity.log" | head -20
  echo "Unity 打包失败，看 $SMB/gfmod_build/$JOB/unity.log"; exit 1
fi
mkdir -p "$(dirname "$OUT_BUNDLE")"
cp "$SMB/gfmod_build/$JOB/out/$BFILE" "$OUT_BUNDLE"
cp "$SMB/gfmod_build/$JOB/out/$BFILE.json" "$W/$VARIANT/$BFILE.json"
ls -la "$OUT_BUNDLE"

echo "== 5. 离线核对"
python3 -m gfassets.herocheck_body "$OUT_BUNDLE" "$NAME"

if [ "$RENDER" = 1 ]; then
  echo "== 6. 预览（从包里读网格 / 骨架 / clip 摆姿势，Blender 渲染）"
  python3 "$HERE/body_preview.py" "$OUT_BUNDLE" "$W/renders" --tag "$VARIANT" --name "$NAME" --blender "$BLENDER"
fi
