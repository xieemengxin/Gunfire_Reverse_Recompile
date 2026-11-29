"""导出一把武器的资源：预制体层级、网格、贴图、材质、动画清单、图标。只读游戏文件。通用部分见 export_core.py。"""
from __future__ import annotations

import os
from typing import List, Optional

from . import export_core
# 沿用旧的名字（测试与外部脚本从这里取）
from .export_core import (MODEL_FORMAT, SRGB_SLOTS, Store, build_model_json, color_space_srgb,  # noqa: F401
                          default_clip_of, file_sha1, get_tree, parse_mono_header, safe_name, texture_format_name,
                          unique_name, vec)

WEAPON_DIR = "res/characters/weapons/%s"
ART_DIR = "arts/artres/characters/weapons/%s"
ICON_ATLAS = "res/atlas/weaponicon/weaponicon"


class Exporter(export_core.Exporter):
    KIND = "武器"

    def prefab_dirs(self) -> List[str]:
        return [WEAPON_DIR % self.model, ART_DIR % self.model]

    def export_icon(self) -> Optional[dict]:
        b = self.idx.path_to_bundle.get(ICON_ATLAS)
        if b is None:
            self.store.problem("索引中没有图标图集 %s" % ICON_ATLAS)
            return None
        env = self.store.load_bundle(b)
        hits = [o for o in env.objects if o.type.name == "Sprite" and o.peek_name() == self.model]
        if not hits:
            self.store.problem("图标图集 %s 中没有名为 %s 的子图" % (b, self.model))
            return None
        s = hits[0].read()
        img = s.image
        img.save(os.path.join(self.out, "icon.png"))
        info = {"file": "icon.png", "bundle": b, "sprite_path_id": hits[0].path_id, "size": list(img.size),
                "sprite_rect": [s.m_Rect.x, s.m_Rect.y, s.m_Rect.width, s.m_Rect.height]}
        if len(hits) > 1:
            self.store.problem("图标图集中有 %d 个名为 %s 的子图，取第一个" % (len(hits), self.model))
        return info


def run(model: str, outdir: str, index_path: str, cache_dir: str) -> int:
    return export_core.run_export(Exporter, model, outdir, index_path, cache_dir)
