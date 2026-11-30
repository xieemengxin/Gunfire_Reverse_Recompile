import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 测试里的每一次 gfmod build 都核对功能表（gfmod_sdk/data/loader_features.json）：client.json 出现没登记的字段 / 取值就报错——
# 平台新增 client.json 字段时必须登记进功能表并递增 loader_version（tests/test_loader_features.py 对表做快照）
os.environ.setdefault("GFMOD_STRICT_FEATURES", "1")
