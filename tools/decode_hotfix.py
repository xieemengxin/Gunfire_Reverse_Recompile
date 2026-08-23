#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解 HotfixDumper 抓下来的服务器热补丁代码。

游戏有四条运行时代码下发通道（都在 clientlogic/clinterface/clclient/）：

  clc_version.UpdateLogicScript            明文源码 -> exec
  clc_version.UpdateLogicEncryptScript     base64 -> DES 解密 -> exec       <- 本脚本负责解
  clc_version.UpdateLogicScriptByteCode    base64 -> marshal.loads -> exec  <- 直接是 pyc
  clc_pyextend.ExcetLeafCode               base64 -> marshal -> exec(code, 模块.__dict__)

加密参数（逆自 scriptclient/myutil/cipher.py）：
    CDESCipher('CBC')，PAD_PKCS5
    默认 key 'QIANGHUO'（clc_version.ENCRYPT_KEY_LIST 异或下标算出来的也是它）
    md5hex = md5(key).hexdigest()
    DES key = md5hex[:8]      IV = md5hex[-8:]

用法：
    python3 tools/decode_hotfix.py --dir "<游戏>/BepInEx/plugins/gugu-dev-GuGuMod/Hotfix"
    python3 tools/decode_hotfix.py --dir <同上> --decompile      # 顺带跑 convert + pycdc
    python3 tools/decode_hotfix.py --selftest
"""
import argparse
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_KEY = "QIANGHUO"
PYC_MAGIC_36 = b"\x33\x0d\x0d\x0a"


def des_params(passphrase: str = DEFAULT_KEY):
    """复刻 cipher.CDESCipher.GetEncryptKeyAndIV"""
    h = hashlib.md5(passphrase.encode()).hexdigest()
    return h[:8].encode(), h[-8:].encode()


def des_decrypt(data: bytes, passphrase: str = DEFAULT_KEY) -> bytes:
    key, iv = des_params(passphrase)
    try:
        from Crypto.Cipher import DES  # pycryptodome
        plain = DES.new(key, DES.MODE_CBC, iv).decrypt(data)
    except ImportError:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        dec = Cipher(algorithms.TripleDES(key * 3), modes.CBC(iv)).decryptor()
        plain = dec.update(data) + dec.finalize()
    # PKCS5 去填充
    if plain:
        pad = plain[-1]
        if 1 <= pad <= 8 and plain[-pad:] == bytes([pad]) * pad:
            plain = plain[:-pad]
    return plain


def des_encrypt(data: bytes, passphrase: str = DEFAULT_KEY) -> bytes:
    key, iv = des_params(passphrase)
    pad = 8 - (len(data) % 8)
    data = data + bytes([pad]) * pad
    try:
        from Crypto.Cipher import DES
        return DES.new(key, DES.MODE_CBC, iv).encrypt(data)
    except ImportError:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        enc = Cipher(algorithms.TripleDES(key * 3), modes.CBC(iv)).encryptor()
        return enc.update(data) + enc.finalize()


def selftest() -> int:
    """验证 key 派生 + DES-CBC/PKCS5 实现。

    本来想拿游戏自带的 pyDes 当参照，但 decompiled_data3_full 里那份是 pycdc 的产物，
    有 9 处 while True 循环重建坏了，import 进来直接死循环——不能当 oracle。
    改成让 pycryptodome 和 cryptography 两个独立实现互相对拍。
    """
    key, iv = des_params()
    print("key 派生（复刻 cipher.CDESCipher.GetEncryptKeyAndIV）：")
    print("  md5('%s') = %s" % (DEFAULT_KEY, hashlib.md5(DEFAULT_KEY.encode()).hexdigest()))
    print("  DES key = %s   IV = %s" % (key.decode(), iv.decode()))

    ok = True
    sample = b"import os\nprint('hotfix ran', os.getpid())\n"

    ct = des_encrypt(sample)
    r = des_decrypt(ct)
    print("  往返:", "ok" if r == sample else "失败 %r" % r)
    ok = ok and r == sample

    # 两个独立实现算同一段密文，结果必须一致
    impls = {}
    try:
        from Crypto.Cipher import DES
        impls["pycryptodome"] = DES.new(key, DES.MODE_CBC, iv).encrypt(
            sample + bytes([8 - len(sample) % 8]) * (8 - len(sample) % 8))
    except ImportError:
        pass
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        e = Cipher(algorithms.TripleDES(key * 3), modes.CBC(iv)).encryptor()
        impls["cryptography"] = e.update(
            sample + bytes([8 - len(sample) % 8]) * (8 - len(sample) % 8)) + e.finalize()
    except Exception:
        pass
    if len(impls) >= 2:
        vals = list(impls.values())
        same = all(v == vals[0] for v in vals)
        print("  %s 两个实现互相对拍: %s" % (" / ".join(impls), "一致" if same else "不一致"))
        ok = ok and same
    else:
        print("  [warn] 只有 %s 一个实现，无法交叉验证" % (list(impls) or ["无"])[0])

    print("\n注意：这只验证了算法和 key 派生。真正确认要等抓到第一个 .des 样本，")
    print("      解出来应该是可读的 Python 源码（这条通道下发的是明文源码，不是字节码）。")
    return 0 if ok else 1


def run_pipeline(bytecode_dir: str) -> None:
    """把抓到的 pyc 走一遍 convert + pycdc"""
    conv = os.path.join(ROOT, "converted", "hotfix")
    out = os.path.join(ROOT, "decompiled", "hotfix")
    py36 = ["env", "PYENV_VERSION=3.6.15", "pyenv", "exec", "python"]
    print("[1/2] 还原 opcode ->", conv)
    subprocess.run(py36 + [
        os.path.join(ROOT, "tools", "gunfire_pyc_convert.py"), "convert-dir",
        "--in-dir", bytecode_dir, "--out-dir", conv,
        "--map-json", os.path.join(ROOT, "tools", "opcode_map.json"),
    ], check=False)
    print("[2/2] 反编译 ->", out)
    subprocess.run([sys.executable,
                    os.path.join(ROOT, "tools", "pycdc_decompile_dir.py"),
                    "--in-dir", conv, "--out-dir", out], check=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", help="HotfixDumper 的输出目录")
    ap.add_argument("--key", default=DEFAULT_KEY)
    ap.add_argument("--decompile", action="store_true", help="顺带跑 convert + pycdc")
    ap.add_argument("--selftest", action="store_true")
    opt = ap.parse_args()

    if opt.selftest:
        return selftest()
    if not opt.dir:
        ap.error("给个 --dir，或者用 --selftest")

    enc_dir = os.path.join(opt.dir, "encrypted")
    src_dir = os.path.join(opt.dir, "source")
    bc_dir = os.path.join(opt.dir, "bytecode")
    os.makedirs(src_dir, exist_ok=True)

    n_enc = 0
    if os.path.isdir(enc_dir):
        for name in sorted(os.listdir(enc_dir)):
            if not name.endswith(".des"):
                continue
            raw = open(os.path.join(enc_dir, name), "rb").read()
            try:
                plain = des_decrypt(raw, opt.key)
            except Exception as exc:
                print("  [err] %s 解密失败: %r" % (name, exc))
                continue
            dst = os.path.join(src_dir, name[:-4] + ".py")
            with open(dst, "wb") as fh:
                fh.write(plain)
            n_enc += 1
            head = plain[:70].decode("utf-8", "replace").replace("\n", " ")
            print("  解密 %-28s -> source/%s  | %s" % (name, os.path.basename(dst), head))

    n_bc = len([f for f in os.listdir(bc_dir)]) if os.path.isdir(bc_dir) else 0
    n_src = len([f for f in os.listdir(src_dir)]) if os.path.isdir(src_dir) else 0
    calls = os.path.join(opt.dir, "calls.log")

    print("\n汇总：")
    print("  解密了 %d 个加密块" % n_enc)
    print("  字节码 %d 个（bytecode/*.pyc，已带 3.6 头）" % n_bc)
    print("  源码   %d 个（source/）" % n_src)
    if os.path.exists(calls):
        with open(calls, encoding="utf-8") as fh:
            lines = fh.readlines()
        print("  CallPyFunc 调用记录 %d 条 -> %s" % (len(lines), calls))
        seen = {}
        for ln in lines:
            fn = ln.split("] ", 1)[-1].split("  len=")[0]
            seen[fn] = seen.get(fn, 0) + 1
        for fn, c in sorted(seen.items(), key=lambda kv: -kv[1])[:12]:
            print("     %-52s %d 次" % (fn, c))

    if opt.decompile and n_bc:
        run_pipeline(bc_dir)
    elif n_bc:
        print("\n反编译字节码：")
        print("  python3 tools/decode_hotfix.py --dir %s --decompile" % opt.dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
