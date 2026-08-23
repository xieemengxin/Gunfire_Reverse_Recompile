/**
 * FLS0 包（data0 / mdataN）读写，移植自 tools/fls0_repack.py。
 *
 *   +0  4  魔数 "0SLF"
 *   +4  4  条目数
 *   +8  4  TOC 偏移（TOC 一定在文件末尾）
 *   +12 .. 数据区
 *
 * TOC 每条 16 字节 <u32 hash><u32 encUnk><u32 encSize><u32 encOffset>，按下标 i 加密：
 *   encUnk    = i*0x0E7C83D2 + hash          (解出来的 unk 实测恒为 0)
 *   encSize   = size   ^ (hash*encUnk + 0x0DF25E)
 *   encOffset = offset ^ (encSize*i*0xF718FE + 0x0D59D16C)
 *
 * 文本资源（.txt/.json，走 C_frscene.ReadFile 的）内容还有一层 XOR；
 * navmesh/pxsc/hidepos/flynav 这类引擎直读的二进制是明文。
 */
export const FLS0_MAGIC = 0x464c5330
const HEADER_SIZE = 12
const TOC_ENTRY_SIZE = 16
const UNK_STEP = 0x0e7c83d2
const SIZE_CONST = 0x0df25e
const OFFSET_MUL = 0xf718fe
const OFFSET_CONST = 0x0d59d16c
const XOR_ADD = 9581739
const XOR_KEY = 0x937f4912

const u32 = (x: number) => x >>> 0
const imul = (a: number, b: number) => Math.imul(a, b) >>> 0

export interface Fls0Entry {
  hash: number
  data: Uint8Array
}

/** 自逆变换：4 字节一组异或 key，尾巴按字节。 */
export function fls0Xor(raw: Uint8Array, fileHash: number): Uint8Array {
  const out = raw.slice()
  const key = u32(u32(fileHash + XOR_ADD) ^ XOR_KEY)
  const dv = new DataView(out.buffer, out.byteOffset, out.byteLength)
  const whole = Math.floor(out.length / 4) * 4
  for (let p = 0; p + 4 <= whole; p += 4) {
    dv.setUint32(p, u32(dv.getUint32(p, true) ^ key), true)
  }
  const kb = [key & 0xff, (key >>> 8) & 0xff, (key >>> 16) & 0xff, (key >>> 24) & 0xff]
  for (let i = 0; i < out.length % 4; i++) out[whole + i] ^= kb[i]
  return out
}

export function isFls0(buf: Uint8Array): boolean {
  if (buf.length < HEADER_SIZE) return false
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength)
  return dv.getUint32(0, true) === FLS0_MAGIC
}

/** 解析出条目列表，顺序保持数据区的物理顺序（重打包沿用，方便逐字节比对）。 */
export function parseFls0(buf: Uint8Array): Fls0Entry[] {
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength)
  if (buf.length < HEADER_SIZE || dv.getUint32(0, true) !== FLS0_MAGIC) {
    throw new Error('不是 FLS0 包（魔数对不上）')
  }
  const count = dv.getUint32(4, true)
  const tocOff = dv.getUint32(8, true)
  if (tocOff + count * TOC_ENTRY_SIZE !== buf.length) {
    throw new Error(`TOC 长度对不上：toc=${tocOff} count=${count} size=${buf.length}`)
  }
  const raw: { hash: number; offset: number; size: number }[] = []
  for (let i = 0; i < count; i++) {
    const base = tocOff + i * TOC_ENTRY_SIZE
    const hash = dv.getUint32(base, true)
    const encUnk = dv.getUint32(base + 4, true)
    const encSize = dv.getUint32(base + 8, true)
    const encOffset = dv.getUint32(base + 12, true)
    const size = u32(encSize ^ u32(imul(hash, encUnk) + SIZE_CONST))
    const offset = u32(encOffset ^ u32(imul(imul(encSize, i), OFFSET_MUL) + OFFSET_CONST))
    if (offset + size > buf.length) {
      throw new Error(`条目 0x${hash.toString(16)} 越界 (off=${offset} size=${size})`)
    }
    raw.push({ hash, offset, size })
  }
  raw.sort((a, b) => a.offset - b.offset)
  return raw.map((e) => ({ hash: e.hash, data: buf.subarray(e.offset, e.offset + e.size) }))
}

/** 重建整包。TOC 按 hash 升序（游戏侧二分查找），数据区沿用给定顺序。 */
export function buildFls0(entries: Fls0Entry[]): Uint8Array {
  let total = HEADER_SIZE
  for (const e of entries) total += e.data.length
  const tocOff = total
  const out = new Uint8Array(total + entries.length * TOC_ENTRY_SIZE)
  const dv = new DataView(out.buffer)

  const placed: { hash: number; offset: number; size: number }[] = []
  let cur = HEADER_SIZE
  for (const e of entries) {
    placed.push({ hash: e.hash, offset: cur, size: e.data.length })
    out.set(e.data, cur)
    cur += e.data.length
  }

  const ordered = placed.slice().sort((a, b) => (a.hash >>> 0) - (b.hash >>> 0))
  ordered.forEach((m, i) => {
    const encUnk = u32(imul(i, UNK_STEP) + m.hash)
    const encSize = u32(m.size ^ u32(imul(m.hash, encUnk) + SIZE_CONST))
    const encOffset = u32(m.offset ^ u32(imul(imul(encSize, i), OFFSET_MUL) + OFFSET_CONST))
    const base = tocOff + i * TOC_ENTRY_SIZE
    dv.setUint32(base, m.hash, true)
    dv.setUint32(base + 4, encUnk, true)
    dv.setUint32(base + 8, encSize, true)
    dv.setUint32(base + 12, encOffset, true)
  })

  dv.setUint32(0, FLS0_MAGIC, true)
  dv.setUint32(4, placed.length, true)
  dv.setUint32(8, tocOff, true)
  return out
}

const dec = new TextDecoder('utf-8')
const enc = new TextEncoder()

/** 文本条目：先去 XOR 再按 UTF-8 解，尾部可能有 NUL 填充，截掉。 */
export function decodeTextEntry(data: Uint8Array, hash: number): string {
  const plain = fls0Xor(data, hash)
  // 尾部可能有 NUL 填充，截掉再解码
  let n = plain.length
  while (n > 0 && plain[n - 1] === 0) n--
  return dec.decode(plain.subarray(0, n))
}

export function encodeTextEntry(text: string, hash: number): Uint8Array {
  return fls0Xor(enc.encode(text), hash)
}
