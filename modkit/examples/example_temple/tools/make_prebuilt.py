"""重新生成地图的预构建逻辑层文件 maps/temple/logic/（pxsc + 导航网格）。
需要外部工具：PhysX cooking（gfcook.exe）与游戏自带的 RecastTool64.dll，见 modkit/maps/README.md。
Windows：set GFMOD_COOK=<gfcook.exe> / set GFMOD_GAME_DIR=<游戏目录>；macOS / Linux 开发：GFMOD_COOK_SSH、GFMOD_BAKE_SSH（见 modkit/maps/README.md）。
改了 map.json（即 layout.py + build_scene.py）之后必须重新生成，否则 gfmod build 会报"预构建文件已过期"。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sdk = os.path.normpath(os.path.join(HERE, "..", "..", "..", "sdk", "gfmod"))
room = os.path.normpath(os.path.join(HERE, "..", "maps", "temple"))
sys.exit(subprocess.call([sys.executable, sdk, "build-map", room, "8000201", "--prebuilt"] + sys.argv[1:]))
