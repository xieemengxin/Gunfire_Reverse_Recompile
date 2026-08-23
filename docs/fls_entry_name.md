# legacy FLS 包内 entry 名的哈希算法

`data0`~`data3` 这类 legacy FLS 是**改过的 ZIP**：本地文件头 + 尾部中央目录，
但 entry 名不是路径，而是两个 64 位哈希拼成的十六进制串。游戏侧由改过的
`Modules/zipimport.c` 在 import 时现算这个名字去查表。

工具：`tools/fls_entry_name.py`（`selftest` / `name` / `hash` / `list` / `verify`）。

---

## 一、三个包各装什么

| 包 | 条目数 | 全是 pyc？ | 内容（来自 `co_filename`） |
|---|---|---|---|
| `data1.fls` | 23941 | 是 | `clientlogic/**` —— 战斗逻辑主体，其中 `cl_platformdata/pc` 11293、`cl_platformdata/mobile` 9773 |
| `data2.fls` | 814 | 是 | `packfls/python36_lib/StableLib/**` —— **Python 3.6 标准库**（asyncio、json、re……） |
| `data3.fls` | 778 | 是 | `scriptclient/**` —— 客户端脚本（emotion / season / achievement / unlock 等） |

`data0.fls` 不是 legacy FLS（尾部魔数对不上），是 FLS0 格式，走
`fls_unpacker_improved.py` 的另一条分支。

> 注：`WORKFLOW.md` 里原来写 data2 是「levelcontrol 关卡控制」、data3「待确认」，
> 按 `co_filename` 看不对，已按上表更正。

---

## 二、中央目录条目布局

尾部 8 字节是 `<u32 中央目录偏移><u32 0xA1985237>`，然后从该偏移起是一串：

| 偏移 | 大小 | 含义 |
|---|---|---|
| +0 | 4 | 魔数 `0x87F2017C` |
| +4 | 2 | 压缩方式（0=存储，8=raw deflate） |
| +6 | 4 | mtime（Unix 时间戳，data1 里落在 2018-01 ~ 2019-06） |
| +10 | 4 | CRC |
| +14 | 4 | 压缩后大小 |
| +18 | 4 | 原始大小 |
| +22 | 4 | 本地头偏移（本地头魔数 `0xA0975237`，头长 0x12） |
| +26 | 2 | 名字长度 |
| +28 | n | 名字，**逐字节 XOR 0xA5** |

---

## 三、entry 名

```
name = sprintf("%llx%llx", H(prefix_key), H(path_key))
```

`%llx` **不补零**，所以名字长度是 29~32 不等（data1 里 32 长的 23187 条、31 长的
709 条、30 长的 39 条……）。写包的时候不要硬格式化成 32 位。

两个 key 按 zipimporter 的 `prefix` 分两种情况（对应 DLL 里的
`PyUnicode_FromFormat` 分支）：

| | `prefix_key` | `path_key` |
|---|---|---|
| prefix 为空 | `""` | `"/" + 相对包根的路径` |
| prefix 非空 | `"/" + prefix` | 相对 prefix 的路径（**无**前导 `/`） |

`H("") = 0x31983958ffffffff`，所以绝大多数 entry 名都以 `31983958ffffffff` 开头。

实测（全部 100% 命中）：

| 包 | 条数 | prefix | 相对路径 |
|---|---|---|---|
| data1 | 23915 | `""` | `co_filename` 去掉头一层 `clientlogic/` |
| data1 | 26 | `"clinterface/"` | `co_filename` 去掉两层 `clientlogic/clinterface/` |
| data2 | 814 | `""` | 去掉三层 `packfls/python36_lib/StableLib/` |
| data3 | 778 | `""` | 去掉一层 `scriptclient/` |

`H("/clinterface/") = 0x301b9cd1821cee11` —— 这就是 data1 里那 26 个
`clientlogic/clinterface/**` 用的前半。

例：

```
cl_achievement/mobile/s1092.pyc          -> 31983958ffffffff29916045af2c420e
clclient/clc_cmd.pyc  (prefix=clinterface/) -> 301b9cd1821cee11ec19b2859e6d2359
```

---

## 四、哈希函数

两路并行，一路 SAX（移位-加-异或），一路乘法：

```python
def fls_hash64(s):
    h1 = 0x4E67C6A7
    h2 = 0
    for byte in s.encode('utf-8'):
        c = 0x2F if byte == 0x5C else byte      # '\' -> '/'
        v = c - 256 if c >= 0x80 else c         # 字节按【有符号】扩展成 int32
        h1 ^= (h1 << 5) + v + (h1 >> 2)         # 全部 int32 运算，>> 是算术右移
        h2  = h2 * 0x1003F + v
    lo = sign_extend64(h2)                      # movsxd rax, r9d
    return ((h1 << 32) | lo) ^ 0x7FFFFFFFFFFFFFFF
```

三个容易踩的点：

1. **不折叠大小写**。FLS0/mdata 用的 `tools/namehash_pure.py` 会先 `upper()`
   且只返回 32 位，是完全不同的另一套算法，别混用。
2. **字节按有符号扩展**。非 ASCII（UTF-8 多字节）会当负数参与运算。
3. `sign_extend64(h2)` 之后是 `or`，h2 为负时高 32 位被或成全 1，异或
   `0x7FFF...` 之后变成 `80000000` —— 这就是为什么包里约一半 entry 名中间有个
   `80000000`（data1：23941 条里 11952 条）。这不是标志位，是符号扩展的副作用。

---

## 五、逆向出处

改过的是 `Modules/zipimport.c`。仓库里 `m1logic_recompiler/` 的那份是**原版**
（编译器用不到加载逻辑，所以没移植），得从 DLL 里读：

* 格式串 `"%llx%llx"`：文件偏移 `0x7B00F0` / VA `0x1807B16F0`
* 计算 entry 名的代码：VA `0x1801C97C7`~`0x1801C9A9D`（`__init__.pyc` 分支），
  另一处引用在 `0x1801C7D9C`（普通模块 `.pyc` 分支）
* 关键片段：

```asm
mov  rsi, [r12+0x18]          ; self->prefix
cmp  qword ptr [rsi+0x10], rbp ; len(prefix) == 0 ?
...  lea rcx, "/%U%U%s"        ; 空 prefix：path_key 带前导 '/'
...  lea rcx, "/%U"            ; 非空：prefix_key = "/" + prefix
...  lea rcx, "%U%U%s"         ;       path_key 不带前导 '/'
mov  r8d, 0x4e67c6a7          ; h1 种子
imul r9d, r9d, 0x1003f        ; h2 乘子
sar  ecx, 2                   ; 算术右移
movsxd rax, r9d               ; h2 有符号扩展
shl  rbx, 0x20
or   rbx, rax
movabs rax, 0x7fffffffffffffff
xor  rbx, rax
lea  rdx, "%llx%llx"
```

---

## 六、校验

```bash
python3 tools/fls_entry_name.py selftest

# 用解包出来的 pyc 的 co_filename 反推整包
python3 tools/fls_unpacker_improved.py fls/data3.fls -o extracted/extracted_data3
python3.6 tools/gunfire_pyc_convert.py list-names --in-dir extracted/extracted_data3 > /tmp/n3.txt
python3 tools/fls_entry_name.py verify fls/data3.fls --names /tmp/n3.txt --strip 1
# -> 匹配 778 / 不匹配 0
```

data1 要分两次（主体 `--strip 1`，`clientlogic/clinterface/**` 子树
`--strip 2 --prefix clinterface/`）。
