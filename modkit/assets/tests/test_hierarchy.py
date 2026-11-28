from gfassets import hierarchy as h


def _data():
    gos = {
        1: {"name": "root", "active": True, "layer": 0, "tag": 0, "components": [10, 11]},
        2: {"name": "arm", "active": False, "layer": 1, "tag": 0, "components": []},
        3: {"name": "hand", "active": True, "layer": 0, "tag": 0, "components": [12]},
    }
    tr = {
        100: {"go": 1, "father": None, "children": [200], "pos": [0, 0, 0], "rot": [0, 0, 0, 1], "scale": [1, 1, 1]},
        200: {"go": 2, "father": 100, "children": [300], "pos": [1, 2, 3], "rot": [0, 0, 0, 1], "scale": [1, 1, 1]},
        300: {"go": 3, "father": 200, "children": [100], "pos": [0, 1, 0], "rot": [0, 0, 0, 1], "scale": [2, 2, 2]},  # 故意成环
    }
    desc = {10: {"type": "Animator", "controller": "c"}, 11: {"type": "MonoBehaviour", "script": {"class": "Foo"}, "data_size": 4},
            12: {"type": "MeshFilter", "mesh": "m"}}
    return tr, gos, desc


def test_paths_and_tree():
    tr, gos, desc = _data()
    root = h.build_hierarchy(100, tr, gos, desc.get)
    assert root["name"] == "root" and root["path"] == "root"
    arm = root["children"][0]
    assert arm["path"] == "root/arm" and arm["active"] is False and arm["local"]["position"] == [1, 2, 3]
    hand = arm["children"][0]
    assert hand["path"] == "root/arm/hand" and hand["children"] == []  # 环被截断
    assert h.count_nodes(root) == 3
    assert [n["name"] for n in h.walk(root)] == ["root", "arm", "hand"]


def test_summarize():
    tr, gos, desc = _data()
    root = h.build_hierarchy(100, tr, gos, desc.get)
    s = h.summarize(root, depth=1)
    assert s[0] == "root [Animator, Foo]"
    assert s[1] == "  arm"
    assert "1 个子节点" in s[2]


def test_describe_none_skipped():
    tr, gos, desc = _data()
    root = h.build_hierarchy(100, tr, gos, lambda c: None)
    assert root["components"] == []
