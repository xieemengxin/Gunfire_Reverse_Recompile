"""gfmod export level：从仓库里解包出来的数据导出一个原版关的记录、levelinfo 记录与它引用的全部线路 JSON。"""
import json
import os
import shutil

from .errors import BuildError

LEVELCONF_FILE = os.path.join("extracted_data0", "fls0_0xA4ECD129_0000.json")


def default_extracted_dir():
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "..", "extracted"))


def _load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise BuildError("找不到%s: %s" % (what, path))
    except (ValueError, OSError) as e:
        raise BuildError("无法读取%s %s: %s" % (what, path, e))


def suggest_id(level_id):
    """mod 关 id：首位 8，幕号、游戏类型照抄原版关，末两位从 01 起（8 幕 0 0 类型 0 序号）。"""
    return 8000000 + level_id // 100000 % 10 * 100000 + level_id // 100 % 10 * 100 + 1


def render_declaration(level_id, record, line_files, has_info):
    topology = record["topology"]
    order = topology[0] if topology and topology[0] else sorted(int(a) for a in record["arealine"])
    rooms = []
    for area in order:
        lines = record["arealine"].get(str(area), {})
        entries = ", ".join('"%s": %d' % (line_files[name], weight) for name, weight in sorted(lines.items()))
        rooms.append("(%d, {%s})" % (area, entries))
    layer = level_id // 100000 % 10
    lines = [
        "from gfmod import level",
        "",
        "# 由 gfmod export level %d 生成。把线路 JSON 改成你要的样子，再按需要改下面的参数。" % level_id,
        "# id：8 开头的 7 位数，第 2 位必须等于 layer，百位是游戏类型（1 = 歼灭，要在该关序池的 NormalWeight 里）。",
        "# slot：放进第几个关序的关卡池（该幕的第几关）；exclusive=True 让这个池只剩这一关。",
        "level(id=%d, map=%d," % (suggest_id(level_id), record["map"]),
        "      rooms=[%s]," % (",\n             ".join(rooms)),
        "      layer=%d, slot=1," % layer,
        "      weight=100, exclusive=False,",
        "      like=%d," % level_id,
    ]
    if has_info:
        lines.append('      info="levelinfo.json",')
    lines.append("      topology=%s)" % json.dumps(topology))
    return "\n".join(lines) + "\n"


def export_level(level_id, out_dir, extracted_dir=None):
    root = extracted_dir or default_extracted_dir()
    conf = _load_json(os.path.join(root, LEVELCONF_FILE), "关卡表")
    record = conf.get(str(level_id))
    if record is None:
        raise BuildError("关卡表里没有关 %d（数据来自 %s）" % (level_id, os.path.join(root, LEVELCONF_FILE)))
    map_dir = os.path.join(root, "levelconf", str(record["map"]))
    if not os.path.isdir(map_dir):
        raise BuildError("找不到地图 %d 的线路目录: %s" % (record["map"], map_dir))
    names = []
    for lines in record["arealine"].values():
        for name in lines:
            if name not in names:
                names.append(name)
    missing = [n for n in names if not os.path.isfile(os.path.join(map_dir, n + ".json"))]
    if missing:
        raise BuildError("地图 %d 目录里缺少线路文件: %s" % (record["map"], ", ".join(sorted(missing))))
    if os.path.exists(out_dir) and (not os.path.isdir(out_dir) or os.listdir(out_dir)):
        raise BuildError("目录已存在且非空: %s" % out_dir)
    infos = _load_json(os.path.join(map_dir, "levelinfo.json"), "levelinfo") \
        if os.path.isfile(os.path.join(map_dir, "levelinfo.json")) else {}
    info = infos.get(str(level_id))
    os.makedirs(os.path.join(out_dir, "lines"), exist_ok=True)
    line_files = {}
    for name in names:
        shutil.copyfile(os.path.join(map_dir, name + ".json"), os.path.join(out_dir, "lines", name + ".json"))
        line_files[name] = "lines/%s.json" % name
    with open(os.path.join(out_dir, "level.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(dict(record, id=level_id), f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    if info is not None:
        with open(os.path.join(out_dir, "levelinfo.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump(info, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
    with open(os.path.join(out_dir, "level_example.py"), "w", encoding="utf-8", newline="\n") as f:
        f.write(render_declaration(level_id, record, line_files, info is not None))
    return {"lines": len(names), "info": info is not None, "map": record["map"]}
