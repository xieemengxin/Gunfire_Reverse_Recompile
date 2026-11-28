#!/usr/bin/env python3
"""入口：python3 modkit/assets/gfassets.py {index,export} ..."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# 本文件与包同名：把自身从模块缓存里让位给同名目录包
sys.modules.pop("gfassets", None)
from gfassets.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
