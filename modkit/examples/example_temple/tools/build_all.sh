#!/bin/bash
# 从零重新生成整张图（素材已转换过则可跳过第 1 步）。需要：Blender、numpy、Pillow(仅看预览)、
# 开发机上的 Windows 测试机（GFMOD_COOK_SSH / GFMOD_BAKE_SSH 与 unity_pack.sh 里的约定）。
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
MODKIT="$(cd "$HERE/../../.." && pwd)"
: "${GFTEMPLE_ASSETS:?设环境变量 GFTEMPLE_ASSETS = 素材根目录（.../fqly_gltf/风起洛阳，见 README.md）}"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
export GFMOD_COOK_SSH="${GFMOD_COOK_SSH:-CFT-Win:G:\\gfmod_build\\gfcook40\\gfcook.exe}"
export GFMOD_BAKE_SSH="${GFMOD_BAKE_SSH:-CFT-Win|G:/gfmod_build/recast|G:\\gfmod_build\\recast\\RecastTool64.dll}"
cd "$HERE/.."
[ -n "${SKIP_CONVERT:-}" ] || "$BLENDER" -b --python tools/convert_models.py -- --src "$GFTEMPLE_ASSETS" --out models | grep -E "CONVERTED|rror"
python3 tools/build_scene.py                                    # layout.py -> maps/temple/{map.json,visual,textures,meshes}
python3 tools/make_prebuilt.py                                  # 烘焙导航（只保留出生点可达的连通块）+ cook 网格碰撞 -> maps/temple/logic
python3 tools/make_level.py                                     # 线路 levels/temple.json（坐标用导航校验）
python3 tools/check_map.py                                      # 连通性 / 贴合 / 无洞
tools/unity_pack.sh                                             # Unity 打包 -> maps/temple/client
python3 tools/check_bundles.py                                  # UnityPy 自检 + 统计
"$MODKIT/sdk/gfmod" build "$HERE/.." -o "${OUT:-$MODKIT/dev/build/example_temple_mod}"
tools/preview.sh                                                # 预览图 -> modkit/dev/build/example_temple/preview
