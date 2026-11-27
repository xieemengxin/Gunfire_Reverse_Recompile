#!/usr/bin/env python3
"""Gunfire Reborn AssetBundle 前缀工具。

游戏的 assetbundles/* 不加密：文件 = 50 字节前缀 + 原生 UnityFS 包。
加载侧走 AssetBundle.LoadFromFileAsync(path, crc=0, offset=50)，
crc 传 0 所以没有完整性校验，前缀内容不参与加载。

  strip  游戏包 -> 明文 UnityFS（AssetStudio / UnityPy 可直接读）
  wrap   Unity 构建产物 -> 游戏包（补 50 字节前缀）
  info   解析并校验一个包（游戏包或明文包都行）
  list   扫描 assetbundles 目录，列出场景包与 mapId
"""
import argparse
import os
import struct
import sys

PREFIX_LEN = 50
MAGIC = bytes.fromhex('7c6d7972277a73783f')  # b"|myr'zsx?"，全部 3460 个包一致

try:
    import lz4.block as _lz4
except ImportError:
    _lz4 = None


def _decompress(data, out_size, mode):
    """UnityFS 块解压。mode 取 flags & 0x3F。"""
    if mode == 0:
        return data
    if mode in (2, 3):  # LZ4 / LZ4HC
        if _lz4 is None:
            sys.exit('需要 lz4 模块：pip install lz4')
        return _lz4.decompress(data, uncompressed_size=out_size)
    if mode == 1:  # LZMA
        import lzma
        dec = lzma.LZMADecompressor(format=lzma.FORMAT_RAW,
                                    filters=[lzma._decode_filter_properties(
                                        lzma.FILTER_LZMA1, data[:5])])
        return dec.decompress(data[5:], out_size)
    raise ValueError(f'未知压缩方式 {mode}')


def has_prefix(blob):
    return blob[:len(MAGIC)] == MAGIC and blob[PREFIX_LEN:PREFIX_LEN + 7] == b'UnityFS'


def body_of(blob):
    """返回 (明文 bundle 字节, 是否原本带前缀)。"""
    if has_prefix(blob):
        return blob[PREFIX_LEN:], True
    if blob[:7] == b'UnityFS':
        return blob, False
    off = blob.find(b'UnityFS', 0, 4096)
    if off < 0:
        sys.exit('不是 UnityFS 包（也没找到 50 字节前缀）')
    sys.exit(f'UnityFS 在偏移 {off}，既不是 0 也不是 {PREFIX_LEN}，格式意外')


def parse(body):
    """解析 UnityFS 头 + blocksInfo，返回结构 dict。不解压数据块。"""
    p = body.index(b'\0'); sig = body[:p].decode(); p += 1
    ver, = struct.unpack_from('>I', body, p); p += 4
    q = body.index(b'\0', p); unity_ver = body[p:q].decode(); p = q + 1
    q = body.index(b'\0', p); unity_rev = body[p:q].decode(); p = q + 1
    size, comp_size, uncomp_size, flags = struct.unpack_from('>qIII', body, p); p += 20
    if flags & 0x80:  # blocksInfo 在文件尾部
        bi_raw = body[-comp_size:]
    else:
        if ver >= 7:
            p = (p + 15) & ~15  # 对齐
        bi_raw = body[p:p + comp_size]
        p += comp_size
    bi = _decompress(bi_raw, uncomp_size, flags & 0x3F)
    q = 16  # 跳过 uncompressedDataHash
    nblk, = struct.unpack_from('>I', bi, q); q += 4
    blocks = []
    for _ in range(nblk):
        u, c, f = struct.unpack_from('>IIH', bi, q); q += 10
        blocks.append({'uncomp': u, 'comp': c, 'flags': f})
    nnode, = struct.unpack_from('>I', bi, q); q += 4
    nodes = []
    for _ in range(nnode):
        off, sz, fl = struct.unpack_from('>qqI', bi, q); q += 20
        e = bi.index(b'\0', q); nodes.append({'name': bi[q:e].decode(), 'offset': off,
                                              'size': sz, 'flags': fl}); q = e + 1
    return {'sig': sig, 'version': ver, 'unity': unity_ver, 'revision': unity_rev,
            'declared_size': size, 'flags': flags, 'blocks': blocks, 'nodes': nodes,
            'data_offset': p, 'body_len': len(body)}


def cmd_info(args):
    blob = open(args.file, 'rb').read()
    body, had = body_of(blob)
    print(f'文件      {args.file}')
    print(f'大小      {len(blob)} 字节（{"带" if had else "无"} 50 字节前缀）')
    if had:
        print(f'前缀      {blob[:PREFIX_LEN].hex()}')
        print(f'          魔数 {"OK" if blob[:9] == MAGIC else "不匹配"}')
    m = parse(body)
    print(f'格式      {m["sig"]} v{m["version"]}  Unity {m["revision"]}')
    print(f'声明长度  {m["declared_size"]}  实际 body {m["body_len"]}  '
          f'{"一致" if m["declared_size"] == m["body_len"] else "★不一致"}')
    print(f'压缩      flags=0x{m["flags"]:x}（blocksInfo 方式 {m["flags"] & 0x3F}）')
    tot = sum(b['comp'] for b in m['blocks'])
    print(f'数据块    {len(m["blocks"])} 个，压缩合计 {tot}，'
          f'{"与 body 吻合" if tot == m["body_len"] - m["data_offset"] else "★对不上"}')
    print(f'条目      {len(m["nodes"])} 个')
    for n in m['nodes']:
        print(f'  {n["name"]}  {n["size"]} 字节')
    scenes = [n['name'] for n in m['nodes'] if not n['name'].endswith('.sharedAssets')
              and not n['name'].endswith('.resS') and n['name'].startswith('BuildPlayer-')]
    if scenes:
        print(f'场景      {scenes[0]}（游戏要求场景名 == mapId，改号用 remap 命令）')
    if args.verify:
        off = m['data_offset']
        for i, b in enumerate(m['blocks']):
            chunk = body[off:off + b['comp']]; off += b['comp']
            out = _decompress(chunk, b['uncomp'], b['flags'] & 0x3F)
            if len(out) != b['uncomp']:
                sys.exit(f'★ block{i} 解压后 {len(out)} != 期望 {b["uncomp"]}')
        print(f'校验      全部 {len(m["blocks"])} 个块解压通过')


def cmd_strip(args):
    blob = open(args.src, 'rb').read()
    body, had = body_of(blob)
    if not had:
        print('提示：源文件本来就没有前缀，直接复制')
    parse(body)  # 校验
    open(args.dst, 'wb').write(body)
    print(f'{args.src} -> {args.dst}（去掉 {len(blob) - len(body)} 字节，'
          f'{len(body)} 字节明文 UnityFS）')


def cmd_wrap(args):
    body = open(args.src, 'rb').read()
    if has_prefix(body):
        sys.exit('源文件已经带前缀了，不要重复包装')
    if body[:7] != b'UnityFS':
        sys.exit('源文件不是 UnityFS 包')
    parse(body)  # 校验
    prefix = MAGIC + os.urandom(PREFIX_LEN - len(MAGIC))
    open(args.dst, 'wb').write(prefix + body)
    print(f'{args.src} -> {args.dst}（加 {PREFIX_LEN} 字节前缀，'
          f'共 {PREFIX_LEN + len(body)} 字节）')
    print(f'前缀 {prefix.hex()}')
    print('注意：加载侧 offset=50 且 crc=0，前缀内容不被读取，随机填充即可。')


def cmd_list(args):
    d = args.dir
    rows = []
    for name in sorted(os.listdir(d)):
        p = os.path.join(d, name)
        if not os.path.isfile(p):
            continue
        with open(p, 'rb') as f:
            head = f.read(64)
        ok = has_prefix(head)
        kind = ''
        if name.startswith('data') and name[4:].isdigit():
            n = int(name[4:])
            kind = '场景（按需加载）' if n > 100000 else '资源（启动预载）'
        rows.append((name, os.path.getsize(p), ok, kind))
    bad = [r for r in rows if not r[2]]
    print(f'{len(rows)} 个包，{len(rows) - len(bad)} 个前缀正常')
    if bad:
        print('前缀异常:', [r[0] for r in bad])
    if args.scenes:
        for name, size, ok, kind in rows:
            if kind.startswith('场景'):
                print(f'  {name:16s} {size:>10,}  mapId={name[4:]}')


def _rebuild(hdr_parts, nodes, blocks, payload, comp_mode):
    """按原布局重建 UnityFS：头 + blocksInfo(LZ4) + 数据块。"""
    sig, ver, uver, urev, flags = hdr_parts
    # 数据块：沿用原来的未压缩尺寸切分，逐块重新压缩
    chunks, off = [], 0
    for b in blocks:
        raw = payload[off:off + b['uncomp']]; off += b['uncomp']
        if comp_mode == 0:
            chunks.append((raw, b['uncomp'], 0))
        else:
            chunks.append((_lz4.compress(raw, store_size=False), b['uncomp'], comp_mode))
    # blocksInfo
    bi = bytearray(b'\x00' * 16)
    bi += struct.pack('>I', len(chunks))
    for c, u, f in chunks:
        bi += struct.pack('>IIH', u, len(c), f)
    bi += struct.pack('>I', len(nodes))
    for n in nodes:
        bi += struct.pack('>qqI', n['offset'], n['size'], n['flags'])
        bi += n['name'].encode() + b'\x00'
    bi = bytes(bi)
    bi_c = _lz4.compress(bi, store_size=False)
    body_len = (len(sig) + 1 + 4 + len(uver) + 1 + len(urev) + 1 + 20
                + len(bi_c) + sum(len(c) for c, _, _ in chunks))
    out = bytearray()
    out += sig.encode() + b'\x00'
    out += struct.pack('>I', ver)
    out += uver.encode() + b'\x00' + urev.encode() + b'\x00'
    out += struct.pack('>qIII', body_len, len(bi_c), len(bi), flags)
    out += bi_c
    for c, _, _ in chunks:
        out += c
    assert len(out) == body_len, (len(out), body_len)
    return bytes(out)


def cmd_remap(args):
    """把包内所有 <旧地图号> 字符串换成 <新地图号>（等长），并改目录条目名。

    游戏要求：Unity 场景资产名 == 请求的 mapId，
    且场景内部有 Res/ArtMapRootPrefab/<mapId>/AreaN 之类按号查找的路径。
    """
    old, new = args.old, args.new
    if len(old) != len(new):
        sys.exit(f'新旧地图号长度必须相同（{old} vs {new}），否则会打乱偏移')
    blob = open(args.src, 'rb').read()
    body, _ = body_of(blob)
    m = parse(body)
    if m['flags'] & 0x80:
        sys.exit('暂不支持 blocksInfo 在尾部的包')
    # 拆头
    p = body.index(b'\0'); sig = body[:p].decode(); p += 1
    ver, = struct.unpack_from('>I', body, p); p += 4
    q = body.index(b'\0', p); uver = body[p:q].decode(); p = q + 1
    q = body.index(b'\0', p); urev = body[p:q].decode(); p = q + 1
    # 解压全部数据块
    off = m['data_offset']
    payload = bytearray()
    for b in m['blocks']:
        chunk = body[off:off + b['comp']]; off += b['comp']
        payload += _decompress(chunk, b['uncomp'], b['flags'] & 0x3F)
    n_hit = bytes(payload).count(old.encode())
    payload = bytes(payload).replace(old.encode(), new.encode())
    nodes = [dict(n) for n in m['nodes']]
    n_node = 0
    for n in nodes:
        if old in n['name']:
            n['name'] = n['name'].replace(old, new); n_node += 1
    comp_mode = m['blocks'][0]['flags'] & 0x3F
    out = _rebuild((sig, ver, uver, urev, m['flags']), nodes, m['blocks'], payload, comp_mode)
    prefix = MAGIC + os.urandom(PREFIX_LEN - len(MAGIC))
    open(args.dst, 'wb').write(prefix + out)
    print(f'{args.src} -> {args.dst}')
    print(f'  载荷内 {old!r} -> {new!r}：{n_hit} 处')
    print(f'  目录条目改名：{n_node} 个 -> {[n["name"] for n in nodes]}')
    print(f'  块 {len(m["blocks"])} 个，重压后 {PREFIX_LEN + len(out):,} 字节'
          f'（原 {len(blob):,}）')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('info', help='解析校验一个包')
    p.add_argument('file'); p.add_argument('--verify', action='store_true',
                                           help='额外解压全部数据块验证完整性')
    p.set_defaults(func=cmd_info)

    p = sub.add_parser('strip', help='游戏包 -> 明文 UnityFS')
    p.add_argument('src'); p.add_argument('dst'); p.set_defaults(func=cmd_strip)

    p = sub.add_parser('wrap', help='明文 UnityFS -> 游戏包')
    p.add_argument('src'); p.add_argument('dst'); p.set_defaults(func=cmd_wrap)

    p = sub.add_parser('remap', help='把包内地图号整体改名（等长）')
    p.add_argument('src'); p.add_argument('dst')
    p.add_argument('old'); p.add_argument('new')
    p.set_defaults(func=cmd_remap)

    p = sub.add_parser('list', help='扫描 assetbundles 目录')
    p.add_argument('dir'); p.add_argument('--scenes', action='store_true',
                                          help='列出场景包')
    p.set_defaults(func=cmd_list)

    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
