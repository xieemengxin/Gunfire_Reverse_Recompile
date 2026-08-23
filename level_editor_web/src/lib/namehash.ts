/**
 * m1logic4.dll 的资源名 hash，移植自 tools/namehash_pure.py。
 * 返回值就是 FLS0 包里的 file_hash。
 *
 *   nameHash('1_0203001.txt') === 0x21DD1A03
 *
 * 中间有 32x32→64 位乘法，用 BigInt 保证不丢精度（调用量很小，够快）。
 */
const M64 = (1n << 64n) - 1n
const HI = 0xffffffff00000000n
const K = 0x267b0b11
const M1 = 0xbdeb77de
const O1 = 0x02040801
const M2 = 0x7d7ebbde
const O2 = 0x00804021
const C1 = 0x9be74448
const C2 = 0x66f42c48

const u32 = (x: number) => x >>> 0
const rol32 = (x: number, n: number) => u32((u32(x) << n) | (u32(x) >>> (32 - n)))
const mul64 = (a: number, b: number) => (BigInt(u32(a)) * BigInt(u32(b))) & M64

function foldA(prod: bigint): number {
  const lo = prod & 0xffffffffn
  const hi = prod >> 32n
  const r = (hi & 0xffffffffn ? 1n : 0n) + lo + hi
  return Number((r + (r & HI ? 1n : 0n)) & 0xffffffffn)
}

function foldB(prod: bigint): number {
  const lo = prod & 0xffffffffn
  const two = 2n * (prod >> 32n)
  const r = (two & HI ? 1n : 0n) + (two & 0xffffffffn) + lo
  return Number((r & HI ? (r + 2n) : r) & 0xffffffffn)
}

function mix(v5: number, v6: number, v7: number, word: number): [number, number] {
  const v8 = u32(word ^ v6)
  const v9 = u32(word ^ v5)
  const a = u32((u32(v7 + v8) & M1) | O1)
  const b = u32((u32(v7 + v9) & M2) | O2)
  return [foldA(mul64(v9, a)), foldB(mul64(v8, b))]
}

function core(name: string): number {
  // 原实现按 latin-1 取字节；资源名都是 ASCII
  const bytes = new Uint8Array(name.length + 8)
  for (let i = 0; i < name.length; i++) bytes[i] = name.charCodeAt(i) & 0xff

  let v4 = rol32(u32(-184907480), 1)
  let v5 = 0x37a8470e
  let v6 = 0x7758b42b
  let v7 = u32(v4 ^ K)
  let p = 0

  if (bytes[0]) {
    for (;;) {
      const b0 = bytes[p], b1 = bytes[p + 1], b2 = bytes[p + 2], b3 = bytes[p + 3]
      let word: number
      if (b1 === 0) word = b0
      else if (b2 === 0) word = b0 | (b1 << 8)
      else if (b3 === 0) word = b0 | (b1 << 8) | (b2 << 16)
      else word = u32(b0 | (b1 << 8) | (b2 << 16) | (b3 << 24))
      ;[v5, v6] = mix(v5, v6, v7, word)
      v4 = rol32(v4, 1)
      v7 = u32(v4 ^ K)
      if (b1 === 0 || b2 === 0 || b3 === 0) break
      p += 4
      if (bytes[p] === 0) break
    }
  }

  const v18 = u32(v6 ^ C1)
  const v19 = u32(v5 ^ C1)
  const a = u32((u32(v7 + v18) & M1) | O1)
  const b = u32((u32(v7 + v19) & M2) | O2)
  const v26 = u32(foldA(mul64(v19, a)) ^ C2)
  const v24 = u32(foldB(mul64(v18, b)) ^ C2)
  const v25 = u32(rol32(v4, 1) ^ K)
  const bf = u32((u32(v25 + v26) & M2) | O2)
  const v30 = foldB(mul64(v24, bf))
  const af = u32((u32(v25 + v24) & M1) | O1)
  const v28 = foldA(mul64(v26, af))
  return u32(v28 ^ v30)
}

const cache = new Map<string, number>()

/** filename 形如 '1_0203001.txt'。逻辑层里 json 资源的后缀一律是 .txt。 */
export function nameHash(filename: string): number {
  const key = filename.toUpperCase().replace(/\\/g, '/')
  let v = cache.get(key)
  if (v === undefined) {
    v = core(key)
    cache.set(key, v)
  }
  return v
}

/** 自检，App 启动时跑一次，算法搬错了立刻能看出来 */
export function nameHashSelfTest(): string | null {
  const cases: [string, number][] = [
    ['1_0203001.txt', 0x21dd1a03],
    ['mapinfo.txt', 0xa298f892],
    ['levelinfo.txt', 0x65c60e29],
    ['levelconf.txt', 0xa4ecd129],
    ['residx.txt', 0xf7eee385],
  ]
  for (const [n, want] of cases) {
    const got = nameHash(n)
    if (got !== want) {
      return `nameHash("${n}") = 0x${got.toString(16).toUpperCase()}，应为 0x${want.toString(16).toUpperCase()}`
    }
  }
  return null
}
