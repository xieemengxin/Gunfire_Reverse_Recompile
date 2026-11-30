"""原生人形映射读取（主机侧，不依赖 Blender）；角色 / 枚举别名只取 skeleton_spec。

VRM 1.0 的拇指改为 Metacarpal / Proximal / Distal：
https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/humanoid.md
"""
import json
from pathlib import Path
import re

from . import glb, skelmap


def aliases():
    return {re.sub(r"[^a-z0-9]", "", name.lower()): role for role, names in skelmap.SPEC["presets"]["unity_humanoid"].items() for name in names}


def from_gltf(doc, overridden=()):
    ext = doc.get("extensions", {})
    lookup = aliases()
    if "VRMC_vrm" in ext:
        bones = ext["VRMC_vrm"]["humanoid"]["humanBones"]
        if not isinstance(bones, dict):
            raise ValueError("VRMC_vrm.humanoid.humanBones 必须是对象")
        for key in list(lookup):
            if "thumb" in key:
                del lookup[key]
        lookup.update({name.lower(): role for name, role in skelmap.SPEC["vrm1_thumb_aliases"].items()})
        entries = [(name, value["node"]) for name, value in bones.items()]
    elif "VRM" in ext:
        bones = ext["VRM"]["humanoid"]["humanBones"]
        if not isinstance(bones, list):
            raise ValueError("VRM.humanoid.humanBones 必须是列表")
        entries = [(value["bone"], value["node"]) for value in bones]
    else:
        return {}
    nodes = doc["nodes"]
    names = [n.get("name") for n in nodes]
    result = {}
    for name, index in entries:
        role = lookup.get(re.sub(r"[^a-z0-9]", "", name.lower()))
        if role is None or role in overridden:
            continue  # 眼 / 下颌等非驱动角色保持额外骨；作者显式 map 优先于文件元数据。
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(nodes):
            raise ValueError("humanBones.%s.node 不是有效节点下标" % name)
        bone = names[index]
        if not isinstance(bone, str) or not bone or names.count(bone) != 1:
            raise ValueError("humanBones.%s 节点无唯一名字，请在 skeleton.map 显式指定" % name)
        if role in result:
            raise ValueError("humanBones 重复角色: " + name)
        result[role] = bone
    return result


def from_unity_meta(doc, overridden=()):
    lookup, result = aliases(), {}
    for item in doc.get("ModelImporter", {}).get("humanDescription", {}).get("human", []):
        role = lookup.get(re.sub(r"[^a-z0-9]", "", item["humanName"].lower()))
        if role is not None and role not in overridden:
            if role in result or not isinstance(item["boneName"], str) or not item["boneName"]:
                raise ValueError("humanDescription.human 的角色重复或骨名为空: " + item["humanName"])
            result[role] = item["boneName"]
    return result


def read(source, overridden=()):
    source = Path(source)
    ext = source.suffix.lower()
    if ext in (".glb", ".vrm"):
        doc, _ = glb.read_glb(source.read_bytes())
        return from_gltf(doc, overridden)
    if ext == ".gltf":
        with open(source, encoding="utf-8") as f:
            return from_gltf(json.load(f), overridden)
    meta = Path(str(source) + ".meta")
    if ext == ".fbx" and meta.is_file():
        try:
            import yaml
        except ImportError as e:
            raise ValueError("读取 Unity .fbx.meta 的人形映射需要 PyYAML（pip install PyYAML）") from e
        try:
            with open(meta, encoding="utf-8") as f:
                doc = yaml.safe_load(f)
        except yaml.YAMLError as e:
            raise ValueError("Unity .meta 不是合法 YAML: " + str(meta)) from e
        if not isinstance(doc, dict):
            raise ValueError("Unity .meta 必须是映射对象: " + str(meta))
        return from_unity_meta(doc, overridden)
    return {}
