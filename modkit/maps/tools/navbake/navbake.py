"""navbake：调用游戏自带的 RecastTool64.dll 把碰撞几何烘焙成 .map3dnavmesh（只能在 64 位 Windows 上跑，需要 Python 3 的 ctypes）。

dll 的接口（对 1210303 试验确认，详见 README.md）：
    initNavLog(void(*log)(const char*), void(*warn)(const char*), void(*err)(const char*))
    bool initCookNavMesh(const char* gset目录, const char* 输出目录, const char* 地图名, int mode)   mode=1：几何由 addStaticObjData 提供（CExportInputGeom）；其它值：从 gset 目录读 .gset+.obj
    void addStaticObjData(const float* verts, int 浮点数个数, const int* tris, int 索引个数, int area)   三角形索引从 1 开始（负数 = 倒数）
    void addAreaBound(const float* bmin, const float* bmax, int area)                                    扩展某个 area 的包围盒
    bool cookNavMesh(const BuildSettings*)    注意参数是设置结构体，不是名字；成功后写 <输出目录>/<地图名>.map3dnavmesh（并在 gset 目录写 <地图名>.gset）
    void releaseNavLog()
BuildSettings（64 字节）：13 个 float（cellSize, cellHeight, agentHeight, agentRadius, agentMaxClimb, agentMaxSlope, regionMinSize,
    regionMergeSize, edgeMaxLen, edgeMaxError, vertsPerPoly, detailSampleDist, detailSampleMaxError）+ 3 个 bool（filterLowHangingObstacles,
    filterLedgeSpans, filterWalkableLowHeightSpans）+ 填充 + int partitionType + int tileSize（0=默认 72 格）。

用法：
    python navbake.py --dll <RecastTool64.dll> --geom <geom.bin> --out <x.map3dnavmesh> [--area ID:x0,y0,z0,x1,y1,z1]... [--set key=value]...
geom.bin：重复的块 [u32 area][u32 浮点数个数][u32 索引个数][float 顶点...][int32 三角形索引(从 1 开始)...]
"""
import argparse
import ctypes
import os
import shutil
import struct
import sys
import tempfile

DEFAULTS = dict(cellSize=0.1, cellHeight=0.1, agentHeight=1.8, agentRadius=0.6, agentMaxClimb=0.5, agentMaxSlope=45.0,
                regionMinSize=8.0, regionMergeSize=20.0, edgeMaxLen=12.0, edgeMaxError=1.8, vertsPerPoly=6.0,
                detailSampleDist=6.0, detailSampleMaxError=1.0,
                partitionType=0, tileSize=72.0, multiVolumeRadiusF=0.0, multiVolumeRadiusS=0.0)
FLOATS = ['cellSize', 'cellHeight', 'agentHeight', 'agentRadius', 'agentMaxClimb', 'agentMaxSlope', 'regionMinSize',
          'regionMergeSize', 'edgeMaxLen', 'edgeMaxError', 'vertsPerPoly', 'detailSampleDist', 'detailSampleMaxError']


def pack_settings(s):
    b = struct.pack('<13f', *[float(s[k]) for k in FLOATS])
    b += struct.pack('<3f', float(s['tileSize']), float(s['multiVolumeRadiusF']), float(s['multiVolumeRadiusS']))
    return b + b'\0' * 4096


def write_gset(path, s):
    """cookNavMesh 开头会读 <gset目录>/<地图名>.gset（RecastDemo 的 geometry set 格式），读不到时 InputGeom 里的体积/跳点计数是
    没初始化的堆内存——这就是不写 gset 时烘焙偶发越界读 / 死循环的根因。这里只写一行 's'：13 个 float + 分区方式 + 包围盒(6) + tileSize 与两个体积半径。
    包围盒写 0：几何的包围盒由 addStaticObjData 的顶点算出。"""
    line = 's ' + ' '.join('%.6f' % float(s[k]) for k in FLOATS) + ' %d' % int(s['partitionType'])
    line += ' 0 0 0 0 0 0 %.6f %.6f %.6f\n' % (float(s['tileSize']), float(s['multiVolumeRadiusF']), float(s['multiVolumeRadiusS']))
    open(path, 'w').write(line)


def read_blocks(path):
    data = open(path, 'rb').read()
    o, out = 0, []
    while o < len(data):
        area, nf, ni = struct.unpack_from('<III', data, o); o += 12
        v = data[o:o + 4 * nf]; o += 4 * nf
        t = data[o:o + 4 * ni]; o += 4 * ni
        out.append((area, nf, ni, v, t))
    return out


def bake(dll_path, blocks, areas, out_path, settings=None, log=print):
    s = dict(DEFAULTS)
    s.update(settings or {})
    work = tempfile.mkdtemp(prefix='navbake_')
    try:
        dll_copy = os.path.join(work, 'RecastTool64.dll')
        shutil.copyfile(dll_path, dll_copy)
        gdir, odir = os.path.join(work, 'gset'), os.path.join(work, 'out')
        os.makedirs(gdir); os.makedirs(odir)
        write_gset(os.path.join(gdir, 'bake.gset'), s)
        d = ctypes.CDLL(dll_copy)
        CB = ctypes.CFUNCTYPE(None, ctypes.c_char_p)
        msgs = []

        def mk(tag):
            def f(m):
                t = m.decode('utf-8', 'replace')
                msgs.append((tag, t))
                log('[%s] %s' % (tag, t))
            return CB(f)
        cbs = [mk('log'), mk('warn'), mk('error')]     # 必须一直引用着，否则被回收后 dll 调到野指针
        d.initNavLog(*cbs)
        d.initCookNavMesh.restype = ctypes.c_bool
        d.cookNavMesh.restype = ctypes.c_bool
        name = 'bake'
        if not d.initCookNavMesh(gdir.encode(), odir.encode(), name.encode(), 1):
            raise RuntimeError('initCookNavMesh 失败：' + '; '.join(m for _, m in msgs))
        keep = []
        for area, nf, ni, v, t in blocks:
            vb = ctypes.create_string_buffer(v + b'\0' * 4096, len(v) + 4096); tb = ctypes.create_string_buffer(t + b'\0' * 4096, len(t) + 4096)
            keep += [vb, tb]
            d.addStaticObjData(vb, nf, tb, ni, area)
        for area, bmin, bmax in areas:
            a = (ctypes.c_float * 3)(*bmin); b = (ctypes.c_float * 3)(*bmax)
            d.addAreaBound(a, b, area)
        sb = pack_settings(s)
        buf = ctypes.create_string_buffer(sb, len(sb))
        ok = d.cookNavMesh(buf)
        produced = os.path.join(odir, name + '.map3dnavmesh')
        if not ok or not os.path.exists(produced):
            raise RuntimeError('cookNavMesh 失败：' + '; '.join(m for _, m in msgs))
        os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
        shutil.copyfile(produced, out_path)
        gset = os.path.join(gdir, name + '.gset')
        return open(gset).read() if os.path.exists(gset) else ''
    finally:
        shutil.rmtree(work, ignore_errors=True)


def worker(a):
    areas = []
    for x in a.area:
        i, rest = x.split(':')
        n = [float(p) for p in rest.split(',')]
        areas.append((int(i), n[:3], n[3:]))
    st = {}
    for x in a.set:
        k, v = x.split('=')
        if k not in DEFAULTS:
            sys.exit('未知设置 ' + k)
        st[k] = float(v)
    g = bake(a.dll, read_blocks(a.geom), areas, a.out, st)
    print('gset:', g.strip())
    print('OK', a.out)
    sys.stdout.flush()
    os._exit(0)     # dll 的静态析构 / 后台线程偶尔让进程退不出去，结果已写完，直接退出


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dll', required=True)
    ap.add_argument('--geom', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--area', action='append', default=[])
    ap.add_argument('--set', action='append', default=[])
    ap.add_argument('--worker', action='store_true', help='内部：在当前进程里直接跑一次（不重试）')
    ap.add_argument('--retries', type=int, default=8)
    ap.add_argument('--timeout', type=int, default=180)
    a = ap.parse_args()
    if a.worker:
        worker(a)
    # RecastTool64.dll 在 rcCalcBounds 里会偶发越界读（实测小几何约 1/4 的运行直接访问违例，偶尔死循环），
    # 所以每次尝试都在子进程里跑、带超时，失败就重试；成功的结果是确定性的（见 README 的重复运行校验）。
    import subprocess
    cmd = [sys.executable, os.path.abspath(__file__), '--worker', '--dll', a.dll, '--geom', a.geom, '--out', a.out]
    for x in a.area:
        cmd += ['--area', x]
    for x in a.set:
        cmd += ['--set', x]
    last = ''
    for attempt in range(1, a.retries + 1):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=a.timeout)
        except subprocess.TimeoutExpired:
            last = '超时（%ds）' % a.timeout
            continue
        if r.returncode == 0 and 'OK' in r.stdout:
            sys.stdout.write(r.stdout)
            print('attempts', attempt)
            return
        last = (r.stdout + r.stderr)[-600:]
    sys.exit('烘焙失败（重试 %d 次）：%s' % (a.retries, last))


if __name__ == '__main__':
    main()
