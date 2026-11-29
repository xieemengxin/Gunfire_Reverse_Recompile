"""重新生成示例地图的预构建逻辑层文件 maps/room/logic/（pxsc + 导航网格）。
需要外部工具：PhysX cooking（gfcook.exe）与游戏自带的 RecastTool64.dll，见 modkit/maps/README.md。
用法（Windows，作者自己的机器）：
    set GFMOD_COOK=<gfcook.exe 路径>
    set GFMOD_GAME_DIR=<游戏目录>
    python make_prebuilt.py
改了 map.json 或网格文件之后必须重新生成，否则 gfmod build 会报"预构建文件已过期"。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sdk = os.path.normpath(os.path.join(HERE, "..", "..", "..", "sdk", "gfmod"))
room = os.path.normpath(os.path.join(HERE, "..", "maps", "room"))
sys.exit(subprocess.call([sys.executable, sdk, "build-map", room, "8000101", "--prebuilt"] + sys.argv[1:]))
