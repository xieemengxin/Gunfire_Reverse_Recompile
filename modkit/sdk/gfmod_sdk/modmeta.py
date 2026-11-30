"""mod.json 的展示元数据（创意工坊界面用）：name / description 可以是字符串或 {语言: 文本}，author、homepage、preview。

语言键与客户端表一致（SimpleCN / TraditionCN / English …）；字符串等价于对所有语言都显示它。
preview 缺省为 mod 目录里的 preview.png（有就随构建带上，没有不报错）；显式写了的必须存在。
"""
import os

from . import skillspec as S
from .errors import BuildError

DEFAULT_PREVIEW = "preview.png"
PREVIEW_EXT = (".png", ".jpg", ".jpeg")


def _localized(meta, key):
    v = meta.get(key)
    if v is None or isinstance(v, str):
        return
    if not isinstance(v, dict) or not v or not all(isinstance(k, str) and k and isinstance(t, str) for k, t in v.items()):
        raise BuildError("mod.json: %s 必须是字符串，或 {语言: 文本} 的非空对象，实际为 %r" % (key, v))


def validate(meta, src_dir):
    """校验展示元数据；返回需要随构建带上的相对路径列表（预览图）。"""
    _localized(meta, "name")
    _localized(meta, "description")
    if "language_fallback" in meta:
        # 本 mod 文本的通用回退（换掉 English -> SimpleCN 那一段；当前语言、繁中 -> 简中、default 不变）。加载器 LangFallback 读它
        try:
            S.check_language_fallback(meta["language_fallback"])
        except S.SpecError as e:
            raise BuildError("mod.json: %s" % e)
    for key in ("author", "homepage"):
        v = meta.get(key)
        if v is not None and not isinstance(v, str):
            raise BuildError("mod.json: %s 必须是字符串，实际为 %r" % (key, v))
    hp = meta.get("homepage")
    if hp and not hp.startswith(("http://", "https://")):
        raise BuildError("mod.json: homepage 必须以 http:// 或 https:// 开头，实际为 %r" % (hp,))
    explicit = meta.get("preview")
    if explicit is not None and not isinstance(explicit, str):
        raise BuildError("mod.json: preview 必须是字符串（mod 目录内的图片路径），实际为 %r" % (explicit,))
    rel = explicit or DEFAULT_PREVIEW
    norm = os.path.normpath(rel).replace(os.sep, "/")
    if os.path.isabs(rel) or norm.startswith("../") or norm == "..":
        raise BuildError("mod.json: preview 必须是 mod 目录内的相对路径，实际为 %r" % (rel,))
    if not norm.lower().endswith(PREVIEW_EXT):
        raise BuildError("mod.json: preview 必须是 png / jpg 图片，实际为 %r" % (rel,))
    if not os.path.isfile(os.path.join(str(src_dir), norm)):
        if explicit:
            raise BuildError("mod.json: preview 文件不存在: %s" % rel)
        return []
    return [norm]


def _is_text(d):
    """{语言: 文本} 形状的字典：键都是语言代号或不分语言的键，值是字符串（觉醒说明是每级一条的列表）。"""
    keys = set(S.LANG_CODES) | set(S.LANG_NEUTRAL)
    return isinstance(d, dict) and d and all(isinstance(k, str) and k in keys for k in d) and \
        all(isinstance(v, str) or (isinstance(v, list) and all(isinstance(x, str) for x in v)) for v in d.values())


def lang_notes(meta, client, examples=3):
    """构建产物（mod.json 与 client.json）里缺了常用语言（S.LANG_COMMON）的文本：返回给人看的提示（不报错）。
    不分语言的写法（default / ""，即作者写的是字符串）不算缺。玩家看到的是回退链上的下一条（LangFallback）。"""
    missing = {}

    def walk(v, path):
        if _is_text(v):
            if not any(k in v for k in S.LANG_NEUTRAL):
                for lang in S.LANG_COMMON:
                    if lang not in v:
                        missing.setdefault(lang, []).append(path)
            return
        if isinstance(v, dict):
            for k in v:
                walk(v[k], "%s.%s" % (path, k) if path else str(k))
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(x, "%s[%d]" % (path, i))

    walk({k: meta.get(k) for k in ("name", "description") if isinstance(meta.get(k), dict)}, "mod.json")
    walk(client, "")
    notes = []
    for lang in S.LANG_COMMON:
        paths = missing.get(lang)
        if paths:
            more = "" if len(paths) <= examples else " 等"
            notes.append("%d 条文本没有 %s（%s 玩家会按回退链看到别的语言），如 %s%s" % (len(paths), lang, lang, "、".join(paths[:examples]), more))
    return notes
