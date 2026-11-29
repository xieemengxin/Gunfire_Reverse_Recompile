"""烘焙导航网格：把碰撞三角形交给 tools/navbake/navbake.py（它加载游戏自带的 RecastTool64.dll）并取回 .map3dnavmesh。

定位工具的方式（找不到抛 BakeToolMissing，信息里有指引）：
  本机是 64 位 Windows：用当前 Python 直接跑 navbake.py。需要游戏目录（含 Gunfire Reborn_Data/Plugins/RecastTool64.dll）：
      参数 game_dir，或环境变量 GFMOD_GAME_DIR。
  本机不是 Windows（开发用）：GFMOD_BAKE_SSH="<ssh 主机>|<远端工作目录>|<远端 RecastTool64.dll 路径>"，
      几何与结果经 scp 往返，远端用 `python` 运行 navbake.py。
烘焙的输入是世界空间的三角形（顶点、三角形索引 0 起），按区域分组：blocks = [(area, verts, tris)]。
areas = [(area, bmin, bmax)] 额外的区域包围盒（没有几何的区域，如 99；以及 区域+1000 的表）。
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile

from . import pb
from .navmesh import NavMesh

HERE = os.path.dirname(os.path.abspath(__file__))
NAVBAKE = os.path.normpath(os.path.join(HERE, '..', 'tools', 'navbake', 'navbake.py'))
DLL_REL = os.path.join('Gunfire Reborn_Data', 'Plugins', 'RecastTool64.dll')

HELP = ('烘焙导航需要游戏自带的 RecastTool64.dll（只在 64 位 Windows 上能运行）。做法：在 Windows 上设环境变量 GFMOD_GAME_DIR=<游戏目录>'
        '（含 "Gunfire Reborn_Data"），或没有 Windows 时让别人帮你生成 .map3dnavmesh 放进地图目录（预构建模式）。详见 modkit/maps/README.md。')


class BakeToolMissing(RuntimeError):
    pass


class BakeError(RuntimeError):
    pass


def _dll(game_dir):
    game_dir = game_dir or os.environ.get('GFMOD_GAME_DIR')
    if not game_dir:
        return None
    p = os.path.join(game_dir, DLL_REL)
    if not os.path.isfile(p):
        raise BakeToolMissing('游戏目录里没有 %s。%s' % (DLL_REL, HELP))
    return p


def available(game_dir=None):
    try:
        return _mode(game_dir) is not None
    except BakeToolMissing:
        return False


def _mode(game_dir):
    ssh = os.environ.get('GFMOD_BAKE_SSH')
    if ssh and sys.platform != 'win32':
        parts = ssh.split('|', 2)
        if len(parts) != 3:
            raise BakeToolMissing('GFMOD_BAKE_SSH 格式应为 <主机>|<远端工作目录>|<远端 dll 路径>')
        return ('ssh',) + tuple(parts)
    if sys.platform == 'win32':
        dll = _dll(game_dir)
        if dll:
            return ('local', dll)
    raise BakeToolMissing(HELP)


def _pack_blocks(blocks):
    out = bytearray()
    for area, verts, tris in blocks:
        out += struct.pack('<III', area, len(verts) * 3, len(tris) * 3)
        out += b''.join(struct.pack('<3f', *v) for v in verts)
        out += b''.join(struct.pack('<3i', a + 1, b + 1, c + 1) for a, b, c in tris)   # dll 要 1 起的索引
    return bytes(out)


def _area_args(areas):
    args = []
    for a, lo, hi in areas:
        args += ['--area', '%d:%s' % (a, ','.join('%.6f' % x for x in tuple(lo) + tuple(hi)))]
    return args


def _normalize(raw):
    """dll 把 dtTileCacheParams 的最后一个 float 留成没初始化的堆内存（每次不同），原版文件里是 0：置 0，使结果可重复。"""
    nm = NavMesh.from_bytes(raw)
    h = []
    for no, wt, v in nm.header:
        if no == 5:
            f = [(n, w, (pb.pf32(0.0) if n == 13 else x)) for n, w, x in pb.decode(v)]
            v = pb.encode(f)
        h.append((no, wt, v))
    nm.header = h
    return nm.to_bytes()


def bake_navmesh(blocks, areas=(), game_dir=None, settings=None, timeout=900):
    """返回 .map3dnavmesh 的字节。blocks 为空或烘出来没有瓦片时抛 BakeError。"""
    mode = _mode(game_dir)
    if not blocks:
        raise BakeError('没有可烘焙的几何')
    work = tempfile.mkdtemp(prefix='gfbake_')
    try:
        geom = os.path.join(work, 'geom.bin')
        with open(geom, 'wb') as f:
            f.write(_pack_blocks(blocks))
        sets = []
        for k, v in (settings or {}).items():
            sets += ['--set', '%s=%s' % (k, v)]
        out = os.path.join(work, 'out.map3dnavmesh')
        if mode[0] == 'local':
            cmd = [sys.executable, NAVBAKE, '--dll', mode[1], '--geom', geom, '--out', out] + _area_args(areas) + sets
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0:
                raise BakeError('navbake 失败：' + (r.stdout + r.stderr)[-800:])
        else:
            _, host, rdir, rdll = mode
            rdir = rdir.rstrip('\\/')
            tag = os.path.basename(work)
            rg, ro, rs = '%s/%s_geom.bin' % (rdir, tag), '%s/%s_out.map3dnavmesh' % (rdir, tag), '%s/navbake.py' % rdir
            for src, dst in ((geom, rg), (NAVBAKE, rs)):
                subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', src, '%s:%s' % (host, dst)], check=True, timeout=300)
            cmd = 'python "%s" --dll "%s" --geom "%s" --out "%s" %s' % (
                rs.replace('/', '\\'), rdll, rg.replace('/', '\\'), ro.replace('/', '\\'),
                ' '.join(_q(a) for a in _area_args(areas) + sets))
            r = subprocess.run(['ssh', '-o', 'BatchMode=yes', host, cmd], capture_output=True, text=True, timeout=timeout)
            if r.returncode != 0:
                raise BakeError('远端 navbake 失败：' + (r.stdout + r.stderr)[-800:])
            subprocess.run(['scp', '-q', '-o', 'BatchMode=yes', '%s:%s' % (host, ro), out], check=True, timeout=300)
            subprocess.run(['ssh', '-o', 'BatchMode=yes', host, 'del "%s" "%s"' % (rg.replace('/', '\\'), ro.replace('/', '\\'))],
                           capture_output=True, timeout=60)
        with open(out, 'rb') as f:
            raw = f.read()
        nm = NavMesh.from_bytes(raw)
        if not nm.tiles:
            raise BakeError('烘焙结果没有任何导航瓦片（几何里没有可行走面？）')
        return _normalize(raw)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _q(a):
    return '"%s"' % a if (' ' in a or ',' in a) else a
