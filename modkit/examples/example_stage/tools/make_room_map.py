"""生成示例地图 maps/room/map.json：28.8m x 28.8m 的房间（4x4 个导航瓦片）+ 三个掩体盒子。
用法：python3 modkit/examples/example_stage/tools/make_room_map.py
map.json 本身就是源文件，可以直接手改；这个脚本只是把"房间 = 地面 + 四面墙"的样板写出来。
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "..", "maps")))
from gfmaps.build_map import room  # noqa: E402

boxes = room([0, 0, 28.8, 28.8], y=0.0, wall_height=4.0, wall_thickness=1.0, area=1, name="room")
boxes += [
    {"name": "cover_a", "kind": "cover", "area": 1, "center": [10.0, 1.0, 14.4], "size": [4.0, 2.0, 4.0]},
    {"name": "cover_b", "kind": "cover", "area": 1, "center": [18.0, 1.0, 9.0], "size": [3.0, 2.0, 6.0]},
    {"name": "cover_c", "kind": "cover", "area": 1, "center": [20.0, 1.0, 21.0], "size": [6.0, 2.0, 2.0], "rotation": [0, 90, 0]},
]
desc = {
    "format": 1,
    "name": {"SimpleCN": "试炼房间", "English": "Trial Room"},
    "like": 1230111,                       # 客户端各表（后处理、小地图、背景音……）克隆这张原版地图的行
    "areas": [1, 99],
    "walkable": [{"area": 1, "rect": [0, 0, 28.8, 28.8], "y": 0.0}],
    "boxes": boxes,
    "scene": {},                           # 空 = 用默认的光照与雾（取自原版小场景）；可写 colors / light_color / fog_color 等，见 docs/map_format.md
}
out = os.path.join(HERE, "..", "maps", "room", "map.json")
with open(out, "w", encoding="utf-8") as f:
    json.dump(desc, f, ensure_ascii=False, indent=2)
    f.write("\n")
print("wrote", os.path.normpath(out))
