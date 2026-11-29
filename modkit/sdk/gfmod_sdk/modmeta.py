"""mod.json 的展示元数据（创意工坊界面用）：name / description 可以是字符串或 {语言: 文本}，author、homepage、preview。

语言键与客户端表一致（SimpleCN / TraditionCN / English …）；字符串等价于对所有语言都显示它。
preview 缺省为 mod 目录里的 preview.png（有就随构建带上，没有不报错）；显式写了的必须存在。
"""
import os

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
