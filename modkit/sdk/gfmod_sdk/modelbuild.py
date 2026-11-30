"""gfmod build-model：模型源码构建入口；资源转换只实现于 gfassets.heromodel。"""
import os
import sys

from .errors import BuildError


def build_model(*args, **kwargs):
    assets = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "assets"))
    if assets not in sys.path:
        sys.path.insert(0, assets)
    from gfassets import heromodel
    # CLI 的输入错误按现有 BuildError 报告；不在转换器内部吞掉异常或继续打包。
    try:
        return heromodel.build_model(*args, **kwargs)
    except (ValueError, OSError) as e:
        raise BuildError(str(e)) from e
