"""资源包索引：扫描、增量、断点续跑。"""
from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, Iterable, List, Optional

from . import paths
from .bundle import BundleFormatError, read_bundle_info

FORMAT = 1


def needs_read(rec: Optional[dict], size: int, mtime_ns: int, only: Optional[str]) -> bool:
    """增量判定：没有记录、文件大小/mtime 变了、或此前是被 --only 跳过的桩而这次要求不同过滤，都要重读。"""
    if rec is None:
        return True
    if rec.get("size") != size or rec.get("mtime_ns") != mtime_ns:
        return True
    if rec.get("error"):
        return True
    if rec.get("skipped"):
        # 桩：只有同一过滤条件下才可信
        return rec.get("only") != only
    return False


def apply_only(info: dict, only: Optional[str]) -> bool:
    """container 路径是否含子串（不区分大小写）；only 为空恒真。"""
    if not only:
        return True
    o = only.lower()
    return any(o in c.lower() for c in info["container"])


def build_maps(bundles: Dict[str, dict]) -> dict:
    """由逐包记录派生：路径->包、目录->包列表、冲突。"""
    path_to_bundle: Dict[str, str] = {}
    dir_to_bundles: Dict[str, List[str]] = {}
    collisions: Dict[str, List[str]] = {}
    for name in sorted(bundles):
        rec = bundles[name]
        for c in rec.get("container", ()):
            key = paths.normalize_path(c)
            prev = path_to_bundle.get(key)
            if prev is None:
                path_to_bundle[key] = name
            elif prev != name:
                collisions.setdefault(key, [prev]).append(name)
            d = paths.dir_key(c)
            lst = dir_to_bundles.setdefault(d, [])
            if name not in lst:
                lst.append(name)
    return {"path_to_bundle": path_to_bundle, "dir_to_bundles": dir_to_bundles, "collisions": collisions}


def save_index(path: str, bundles_dir: str, bundles: Dict[str, dict]) -> None:
    doc = {"format": FORMAT, "bundles_dir": bundles_dir, "bundles": bundles}
    doc.update(build_maps(bundles))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def load_index(path: str = paths.INDEX_PATH) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    if doc.get("format") != FORMAT:
        raise ValueError("索引格式版本不符: %r" % doc.get("format"))
    return doc


def scan(bundles_dir: str, index_path: str = paths.INDEX_PATH, only: Optional[str] = None,
         workers: int = 16, save_every: int = 300, log=print, reader=read_bundle_info) -> dict:
    """扫描 bundles_dir，增量更新 index_path。返回统计。"""
    bundles: Dict[str, dict] = {}
    if os.path.exists(index_path):
        try:
            old = load_index(index_path)
            if os.path.realpath(old.get("bundles_dir", "")) == os.path.realpath(bundles_dir):
                bundles = old["bundles"]
        except (ValueError, OSError, json.JSONDecodeError):
            bundles = {}
    names = sorted(n for n in os.listdir(bundles_dir) if not n.startswith("."))
    todo = []
    cur: Dict[str, tuple] = {}
    for n in names:
        st = os.stat(os.path.join(bundles_dir, n))
        cur[n] = (st.st_size, st.st_mtime_ns)
        if needs_read(bundles.get(n), st.st_size, st.st_mtime_ns, only):
            todo.append(n)
    for gone in [n for n in bundles if n not in cur]:
        del bundles[gone]
    stats = {"total": len(names), "to_read": len(todo), "read": 0, "errors": 0, "kept": len(names) - len(todo)}
    t0 = time.time()
    log("共 %d 个文件，需读取 %d，沿用 %d" % (len(names), len(todo), stats["kept"]))

    def work(n):
        size, mt = cur[n]
        try:
            info = reader(os.path.join(bundles_dir, n))
        except (BundleFormatError, Exception) as e:  # 单包失败不终止整体
            return n, {"size": size, "mtime_ns": mt, "error": "%s: %s" % (type(e).__name__, e)}
        rec = {"size": size, "mtime_ns": mt, "ab_name": info["ab_name"], "container": info["container"],
               "deps": info["deps"], "cabs": info["cabs"], "mode": info.get("mode")}
        if not apply_only(info, only):
            rec = {"size": size, "mtime_ns": mt, "skipped": True, "only": only, "deps": info["deps"],
                   "cabs": info["cabs"]}
        return n, rec

    done = 0
    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(work, n) for n in todo]
        try:
            for fu in as_completed(futs):
                n, rec = fu.result()
                bundles[n] = rec
                if rec.get("error"):
                    stats["errors"] += 1
                done += 1
                stats["read"] = done
                if done % save_every == 0:
                    save_index(index_path, bundles_dir, bundles)
                    log("  %d/%d  %.0fs" % (done, len(todo), time.time() - t0))
        except KeyboardInterrupt:
            for fu in futs:
                fu.cancel()
            save_index(index_path, bundles_dir, bundles)
            log("已中断，已保存进度（再次运行会续跑）")
            raise
    save_index(index_path, bundles_dir, bundles)
    stats["seconds"] = round(time.time() - t0, 1)
    stats["indexed_bundles"] = sum(1 for r in bundles.values() if not r.get("skipped") and not r.get("error"))
    return stats


class Index:
    """查询封装。"""

    def __init__(self, doc: dict):
        self.doc = doc
        self.bundles_dir = doc["bundles_dir"]
        self.bundles = doc["bundles"]
        self.path_to_bundle = doc["path_to_bundle"]
        self.dir_to_bundles = doc["dir_to_bundles"]

    @classmethod
    def load(cls, path: str = paths.INDEX_PATH) -> "Index":
        return cls(load_index(path))

    def bundle_for(self, resource_path: str) -> Optional[str]:
        return self.path_to_bundle.get(paths.normalize_path(resource_path))

    def entries_in_dir(self, directory: str) -> List[tuple]:
        """目录（小写，无首尾斜杠）下的 (规范化路径, 原 container 路径, 包名)。"""
        d = directory.strip("/").lower()
        out = []
        for b in self.dir_to_bundles.get(d, ()):
            for c in self.bundles[b].get("container", ()):
                if paths.dir_key(c) == d:
                    out.append((paths.normalize_path(c), c, b))
        return sorted(out)

    def deps_of(self, bundle: str, transitive: bool = True) -> List[str]:
        seen: List[str] = []
        stack = list(self.bundles.get(bundle, {}).get("deps", []))
        while stack:
            b = stack.pop(0)
            if b in seen:
                continue
            seen.append(b)
            if transitive:
                stack.extend(self.bundles.get(b, {}).get("deps", []))
        return seen

    def bundle_of_cab(self, cab: str) -> Optional[str]:
        for n, r in self.bundles.items():
            if cab in r.get("cabs", ()):
                return n
        return None
