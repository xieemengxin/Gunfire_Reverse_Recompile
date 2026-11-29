# 运行时日志：追加写到 BepInEx/gfmod/runtime.log。写不了就算了，绝不影响游戏。
import os
import time

g_Path = None


def configure(report_path):
    global g_Path
    g_Path = os.path.join(os.path.dirname(report_path), 'runtime.log') if report_path else None


def write(msg):
    if not g_Path:
        return
    try:
        with open(g_Path, 'a', encoding='utf-8') as f:      # 显式 UTF-8（缺省是系统区域编码，中文 Windows 上是 GBK）
            f.write('%s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), msg))
    except Exception:
        pass
