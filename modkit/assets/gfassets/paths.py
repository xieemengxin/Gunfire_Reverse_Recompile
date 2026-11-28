"""路径约定与默认位置。"""
from __future__ import annotations

import os
import posixpath

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS_ROOT = os.path.dirname(HERE)  # modkit/assets
MODKIT_ROOT = os.path.dirname(ASSETS_ROOT)
BUILD_DIR = os.path.join(MODKIT_ROOT, "dev", "build", "assets")
INDEX_PATH = os.path.join(BUILD_DIR, "index.json")
CACHE_DIR = os.path.join(BUILD_DIR, "cache")
EXPORT_DIR = os.path.join(BUILD_DIR, "export")

DEFAULT_BUNDLES = (
    "/Volumes/192.168.100.249/SteamLibrary/steamapps/common/Gunfire Reborn/"
    "Gunfire Reborn_Data/StreamingAssets/assetbundles"
)


def normalize_path(p: str) -> str:
    """container 路径 / 游戏资源路径 -> 索引键：小写、反斜杠转斜杠、去 "assets/" 前缀与扩展名。

    >>> normalize_path("assets/Res/Characters/Weapons/1002/1002.prefab")
    'res/characters/weapons/1002/1002'
    >>> normalize_path("Res/Atlas/Weaponicon/Weaponicon")
    'res/atlas/weaponicon/weaponicon'
    """
    p = p.replace("\\", "/").strip().lower()
    if p.startswith("assets/"):
        p = p[len("assets/"):]
    head, tail = posixpath.split(p)
    stem, _ext = posixpath.splitext(tail)
    return posixpath.join(head, stem) if head else stem


def dir_key(p: str) -> str:
    """资源路径所在目录的小写形式（游戏用它找包）。"""
    return posixpath.dirname(normalize_path(p))
