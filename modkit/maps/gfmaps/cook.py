"""PhysX cooking 封装：把三角网格 / 点云 cook 成游戏兼容的 cooked 流（NXS MESH v15 / CVXM v13，PhysX 4.0）。

实际工作由 tools/gfcook 编出的 gfcook.exe 完成（PhysX 官方源码，Windows）。定位顺序：
  1. 环境变量 GFMOD_COOK = gfcook.exe 的路径（Windows 上直接运行）
  2. modkit/dev/dist/gfcook.exe（Windows 上）
  3. 环境变量 GFMOD_COOK_SSH = "<ssh 主机>:<远端 gfcook.exe 路径>"（开发用：本机不是 Windows 时通过 ssh 管道调用）
找不到时抛 CookToolMissing，信息里写明怎么办；作者也可以改用"预构建"模式（地图目录里直接放 .pxsc）。
"""
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.normpath(os.path.join(HERE, '..', '..', 'dev', 'dist', 'gfcook.exe'))

HELP = ('找不到 gfcook.exe（网格碰撞的 cooking 工具）。做法之一：在 Windows 上按 modkit/maps/tools/gfcook/README.md 编译，'
        '然后设环境变量 GFMOD_COOK=<gfcook.exe 路径>（或放到 modkit/dev/dist/gfcook.exe）；'
        '没有 Windows 时请让别人帮你生成 .pxsc / .map3dnavmesh 放进地图目录（预构建模式）。')


class CookToolMissing(RuntimeError):
    pass


class CookError(RuntimeError):
    pass


def command():
    """返回启动管道进程的命令行；找不到工具抛 CookToolMissing。"""
    p = os.environ.get('GFMOD_COOK')
    if p:
        if not os.path.isfile(p):
            raise CookToolMissing('GFMOD_COOK 指向的文件不存在：%s。%s' % (p, HELP))
        return [p, '--pipe']
    if sys.platform == 'win32' and os.path.isfile(DIST):
        return [DIST, '--pipe']
    s = os.environ.get('GFMOD_COOK_SSH')
    if s and ':' in s:
        host, exe = s.split(':', 1)
        return ['ssh', '-o', 'BatchMode=yes', host, '"%s" --pipe' % exe]
    raise CookToolMissing(HELP)


def available():
    try:
        command()
        return True
    except CookToolMissing:
        return False


def _mesh_payload(verts, tris):
    b = struct.pack('<II', len(verts), len(tris))
    b += b''.join(struct.pack('<3f', *v) for v in verts)
    b += b''.join(struct.pack('<3I', *t) for t in tris)
    return b


def _convex_payload(points):
    return struct.pack('<I', len(points)) + b''.join(struct.pack('<3f', *v) for v in points)


def cook_many(requests):
    """requests: [('mesh', verts, tris) | ('convex', points)] → [cooked bytes]。
    本地进程：一次启动处理全部。ssh 路径（开发用）：Windows OpenSSH 对"多条请求连续灌入标准输入"会卡死（实测 10 条小网格即复现，
    同一批数据在 Windows 本机管道里正常），所以每条请求单独一次 ssh，4 路并行。"""
    cmd = command()
    if cmd[0] == 'ssh' and len(requests) > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(4) as ex:
            return [r[0] for r in ex.map(lambda r: _run(cmd, [r]), requests)]
    return _run(cmd, requests)


def _run(cmd, requests):
    data = b''
    for r in requests:
        if r[0] == 'mesh':
            pl = _mesh_payload(r[1], r[2]); k = 1
        elif r[0] == 'convex':
            pl = _convex_payload(r[1]); k = 2
        else:
            raise ValueError('kind must be mesh/convex')
        data += struct.pack('<II', k, len(pl)) + pl
    try:
        res = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=600)
    except FileNotFoundError:
        raise CookToolMissing(HELP)
    out, o = [], 0
    buf = res.stdout
    for i in range(len(requests)):
        if o + 8 > len(buf):
            raise CookError('gfcook 输出不完整（返回码 %s）：%s' % (res.returncode, res.stderr.decode('utf-8', 'replace')[:500]))
        st, ln = struct.unpack_from('<II', buf, o); o += 8
        body = buf[o:o + ln]; o += ln
        if st != 0:
            raise CookError('第 %d 项 cooking 失败：%s' % (i, body.decode('utf-8', 'replace')))
        out.append(body)
    return out


def cook_mesh(verts, tris):
    return cook_many([('mesh', verts, tris)])[0]


def cook_convex(points):
    return cook_many([('convex', points)])[0]
