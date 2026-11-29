# 开发用脚本执行口的引导：加载器发现 exec/ 里有待执行的字节码文件时，经游戏自带的送码通道送入，每次只做一件事——调 gfmod._console.poll()。
# 跑在函数体内的 exec 里（见 bootstrap.py），所以写成平铺语句；任何错误只打印，不能影响游戏。
try:
    import gfmod._console as _gfmod_console
    _gfmod_console.poll()
except Exception:
    import traceback as _tb
    _tb.print_exc()
