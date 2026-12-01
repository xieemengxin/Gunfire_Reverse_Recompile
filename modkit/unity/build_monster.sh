#!/bin/bash
# 用独立的 Windows Unity 2018.4 工程打一个本体包。不改游戏、不读取其它工程。
set -euo pipefail
[ "$#" = 2 ] || { echo "用法：$0 <规格目录> <模型目录/model.json>" >&2; exit 2; }
here="$(cd "$(dirname "$0")" && pwd)"
smb=${GFMOD_UNITY_SMB:-/Volumes/192.168.100.249}
host=${GFMOD_UNITY_HOST:-CFT-Win}
unity=${GFMOD_UNITY_EXE:-G:\\Program Files\\Unity\\Editor\\Unity.exe}
p=$(mktemp -d "$smb/gfmod_unity/monster_XXXXXXXX")
job=${p##*/}; out="$smb/gfmod_build/$job"
mkdir "$out"
echo "Unity 工程：${p}；日志：$out/unity.log"
rsync -r --exclude '.*' "$here/GFModAssets/"{Assets,Packages,ProjectSettings} "$p/"
mkdir "$p/Assets/GFMonsterGen"
bundle=$(PYTHONPATH="$here/../assets" python3 -m gfassets.monsterbuild "$1" "$2" "$p/Assets/GFMonsterGen/Source")
ssh -o BatchMode=yes "$host" "cd /d G:\\gfmod_build\\$job && \"$unity\" -batchmode -nographics -quit -projectPath G:\\gfmod_unity\\$job -executeMethod GFModMonsterBuild.Run -gfmodOut G:\\gfmod_build\\$job -logFile G:\\gfmod_build\\$job\\unity.log" || { tail -45 "$out/unity.log" >&2; exit 1; }
grep -F 'GFModMonsterBuild OK' "$out/unity.log" >/dev/null
cp "$out/$bundle" "$(dirname "$2")/$bundle"
echo "已取回 $(dirname "$2")/$bundle"
