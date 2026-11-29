"""导出一只怪物的模型：预制体层级（本体、_model 图鉴、各 ragdoll）、网格、贴图、材质、动画清单。只读游戏文件。通用部分见 export_core.py。

怪物的预制体在 res/characters/monsters/<类别>/<编号>/ 下，类别是 common / elite / boss 之类；编号就是模型号（与 modeldata 的
ModelFile 路径一致）。同一目录里可能还放着别的模型号的预制体（如 2101 目录里有 2117、2119），所以只取名字等于编号、或以 "<编号>_" 开头的。
没有图标（怪物的图标是按种类另配的）。
"""
from __future__ import annotations

import posixpath
from typing import List

from . import export_core

MONSTER_ROOT = "res/characters/monsters"


def find_dir(idx, model: str) -> str:
    """模型号对应的资源目录（小写）：res/characters/monsters/<类别>/<编号>，要求其中有名为 <编号> 的预制体。"""
    hits = sorted(k for k in idx.path_to_bundle
                  if k.startswith(MONSTER_ROOT + "/") and k.count("/") == MONSTER_ROOT.count("/") + 3
                  and posixpath.basename(k) == model and posixpath.basename(posixpath.dirname(k)) == model)
    if not hits:
        raise SystemExit("索引里没有怪物模型 %s（找 %s/<类别>/%s/%s；先运行 index？编号是否是 modeldata 里 ModelFile 所在目录的编号？）"
                         % (model, MONSTER_ROOT, model, model))
    if len(hits) > 1:
        raise SystemExit("怪物模型 %s 在多个类别目录里都有: %s" % (model, ", ".join(hits)))
    return posixpath.dirname(hits[0])


class Exporter(export_core.Exporter):
    KIND = "怪物"
    LOCATORS = False

    def prefab_dirs(self) -> List[str]:
        return [find_dir(self.idx, self.model)]

    def want_prefab(self, norm: str) -> bool:
        name = posixpath.basename(norm)
        return name == self.model or name.startswith(self.model + "_")


def run(model: str, outdir: str, index_path: str, cache_dir: str) -> int:
    return export_core.run_export(Exporter, model, outdir, index_path, cache_dir)
