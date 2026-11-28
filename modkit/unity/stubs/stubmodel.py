"""Unity 序列化模型：从 typedump 的类型 JSON + Il2CppDumper 的 dump.cs 推出"哪些字段会被序列化、顺序如何"。

数据来源（见 README.md）：
  types_all.json   typedump 读 Il2CppDumper 生成的 dummy 程序集得到：类型、基类、字段顺序、字段类型、
                   公有/静态/常量/只读/[NonSerialized] 标志、[Serializable]。
  dump.cs          Il2CppDumper 的文本输出。dummy 程序集里没有 [SerializeField] 这类特性，只有 dump.cs 保留，
                   所以这里只从 dump.cs 取"字段是否带 [SerializeField]"。

套用的 Unity 2018.4 序列化规则见 serialized_fields()/classify()。
"""
from __future__ import annotations

import json
import re
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------- 基础表

# (struct 格式, 字节数, C# 关键字)
PRIMS = {
    "System.Boolean": ("?", 1, "bool"),
    "System.Byte": ("B", 1, "byte"),
    "System.SByte": ("b", 1, "sbyte"),
    "System.Char": ("H", 2, "char"),
    "System.Int16": ("h", 2, "short"),
    "System.UInt16": ("H", 2, "ushort"),
    "System.Int32": ("i", 4, "int"),
    "System.UInt32": ("I", 4, "uint"),
    "System.Int64": ("q", 8, "long"),
    "System.UInt64": ("Q", 8, "ulong"),
    "System.Single": ("f", 4, "float"),
    "System.Double": ("d", 8, "double"),
}
CS_KEYWORD = {k: v[2] for k, v in PRIMS.items()}
CS_KEYWORD["System.String"] = "string"
CS_KEYWORD["System.Object"] = "object"

# 游戏自己的程序集之外、按"引擎内置类型"处理的程序集前缀
def is_engine_asm(asm: str) -> bool:
    return asm is None or asm.startswith(("UnityEngine", "mscorlib", "System", "netstandard", "Mono.", "Unity."))

# 不需要也不能写成桩的基类（它们之上没有序列化字段）
ENGINE_BASES = {
    "UnityEngine.MonoBehaviour", "UnityEngine.Behaviour", "UnityEngine.Component", "UnityEngine.Object",
    "UnityEngine.ScriptableObject", "System.Object", "System.ValueType", "System.Enum",
}

# 需要特殊处理的引擎类型（dummy 里的字段是原生指针，不代表序列化布局）
SPECIAL = {"UnityEngine.AnimationCurve", "UnityEngine.Gradient", "UnityEngine.Color32", "UnityEngine.Events.UnityEvent"}

# 引擎内置的可序列化值类型：dummy 里没有 [Serializable]（它们在原生侧注册），按名单放行，
# 字段布局取 dummy 里的全部实例字段（与引擎序列化顺序一致，仅 Matrix4x4 的字段命名不同、大小相同）。
ENGINE_SERIALIZABLE = {
    "UnityEngine." + n for n in (
        "Vector2 Vector3 Vector4 Quaternion Color Rect Bounds Matrix4x4 LayerMask Vector2Int Vector3Int "
        "RectInt BoundsInt Keyframe PropertyName").split()
}


class Kind:
    """字段的序列化种类。"""
    __slots__ = ("tag", "fmt", "size", "td", "fields", "elem", "name")

    def __init__(self, tag, **kw):
        self.tag = tag
        self.fmt = kw.get("fmt")
        self.size = kw.get("size")
        self.td = kw.get("td")
        self.fields = kw.get("fields")
        self.elem = kw.get("elem")
        self.name = kw.get("name")

    def __repr__(self):
        return "Kind(%s)" % (self.name or self.tag)


class TypeDB:
    def __init__(self, types_json: str, dump_cs: str):
        with open(types_json, encoding="utf8") as f:
            self.types = json.load(f)
        self.by_full: Dict[str, dict] = {}
        self.by_asm_full: Dict[Tuple[str, str], dict] = {}
        for t in self.types:
            self.by_full.setdefault(t["full"], t)
            self.by_asm_full[(t["asm"], t["full"])] = t
        self.serialize_field = self._parse_dump(dump_cs)  # (asm, ns, dottedname) -> set(field name)
        self.warnings: List[str] = []
        self._kind_cache: Dict[str, Optional[Kind]] = {}
        self._fields_cache: Dict[str, list] = {}

    # ------------------------------------------------------------ dump.cs
    @staticmethod
    def _strip_generic(n: str) -> str:
        out, depth = [], 0
        for ch in n:
            if ch == "<":
                depth += 1
            elif ch == ">":
                depth -= 1
            elif depth == 0:
                out.append(ch)
        return "".join(out)

    def _parse_dump(self, path: str):
        res: Dict[Tuple[str, str, str], set] = {}
        images: List[Tuple[int, str]] = []
        ns = ""
        cur = None
        in_fields = False
        pending_sf = False
        hdr = re.compile(r"^(?:\[.*\]\s*)?(?:(?:public|internal|private|protected)\s+)?(?:(?:static|sealed|abstract|readonly|unsafe|partial|ref)\s+)*(?:class|struct|enum|interface)\s+(\S+)")
        fld = re.compile(r"(\w+)(?:\s*=\s*.*)?;\s*//")
        with open(path, encoding="utf8") as f:
            for line in f:
                line = line.rstrip("\n")
                if line.startswith("// Image "):
                    m = re.match(r"// Image \d+: (.+?)\.dll - (\d+)", line)
                    if m:
                        images.append((int(m.group(2)), m.group(1)))  # (起始 TypeDefIndex, 程序集名)
                    continue
                if line.startswith("// Namespace:"):
                    ns = line[len("// Namespace:"):].strip()
                    cur = None
                    in_fields = False
                    continue
                if "// TypeDefIndex:" in line and not line.startswith("\t"):
                    m = hdr.match(line)
                    if m:
                        name = self._strip_generic(m.group(1))
                        idx = int(line.rsplit("TypeDefIndex:", 1)[1])
                        image = [n for st, n in images if st <= idx][-1]
                        cur = (image, ns, name)
                        res.setdefault(cur, set())
                        in_fields = False
                    continue
                if cur is None:
                    continue
                s = line.strip()
                if s == "// Fields":
                    in_fields = True
                    pending_sf = False
                    continue
                if s in ("// Properties", "// Methods", "// Events"):
                    in_fields = False
                    continue
                if not in_fields or not line.startswith("\t"):
                    continue
                if s.startswith("["):
                    if s.startswith("[SerializeField]"):
                        pending_sf = True
                    continue
                m = fld.search(s)
                if m:
                    if pending_sf:
                        res[cur].add(m.group(1))
                    pending_sf = False
        return res

    def has_serialize_field(self, td: dict, field: str) -> bool:
        name = td["full"].replace("/", ".")
        name = re.sub(r"`\d+", "", name)
        ns = td["ns"] or ""
        if ns and name.startswith(ns + "."):
            name = name[len(ns) + 1:]
        s = self.serialize_field.get((td["asm"], ns, name))
        return bool(s and field in s)

    # ------------------------------------------------------------ 类型辅助
    def resolve(self, spec: dict) -> Optional[dict]:
        n = spec.get("n")
        if n is None:
            return None
        asm = spec.get("asm")
        return self.by_asm_full.get((asm, n)) or self.by_full.get(n)

    def base_of(self, td: dict) -> Optional[dict]:
        b = td.get("base")
        return self.resolve(b) if b else None

    def chain(self, td: dict) -> List[dict]:
        out = []
        seen = set()
        while td is not None and td["full"] not in seen:
            seen.add(td["full"])
            out.append(td)
            td = self.base_of(td)
        return out

    def is_unity_object(self, td: dict) -> bool:
        return any(c["full"] == "UnityEngine.Object" for c in self.chain(td))

    def is_game(self, td: dict) -> bool:
        return not is_engine_asm(td["asm"])

    def enum_size(self, td: dict) -> int:
        for f in td["fields"]:
            if f["name"] == "value__":
                return PRIMS[f["type"]["n"]][1]
        return 4

    # ------------------------------------------------------------ 序列化规则
    def classify(self, spec: dict, stack: Tuple[str, ...] = (), in_array: bool = False) -> Optional[Kind]:
        """类型规格 -> Kind；不会被 Unity 序列化则返回 None。"""
        if "arr" in spec:
            if in_array or spec["arr"] != 1:  # 多维数组、数组的数组不序列化
                return None
            e = self.classify(spec["e"], stack, True)
            return Kind("array", elem=e, name=(e.name if e else "?") + "[]") if e else None
        if "gp" in spec or "ref" in spec:
            return None
        n = spec["n"]
        if n in PRIMS:
            fmt, size, _ = PRIMS[n]
            return Kind("prim", fmt=fmt, size=size, name=n.split(".")[-1])
        if n == "System.String":
            return Kind("string", name="string")
        if n == "System.Collections.Generic.List`1":
            if in_array:
                return None
            e = self.classify(spec["g"][0], stack, True)
            return Kind("array", elem=e, name="List<%s>" % e.name) if e else None
        if spec.get("g"):  # 其它泛型实例：2018.4 不序列化
            return None
        td = self.resolve(spec)
        if td is None:
            self.warnings.append("无法解析类型 %s" % n)
            return None
        if td["enum"]:
            return Kind("enum", size=self.enum_size(td), td=td, name=td["name"])
        if td["interface"]:
            return None
        if n in SPECIAL:
            return Kind("special", name=n.split(".")[-1])
        if self.is_unity_object(td):
            return Kind("obj", td=td, name=td["name"])
        engine_ok = n in ENGINE_SERIALIZABLE
        if not td["serializable"] and not engine_ok:
            return None
        if td["abstract"] and not td["valuetype"]:
            return None
        if td["gparams"]:
            return None
        if td["full"] in stack:
            self.warnings.append("递归类型 %s（Unity 会展开 7 层，这里跳过）" % td["full"])
            return None
        if n.startswith(("System.", "UnityEngine.Events.")) and not td["asm"].startswith("UnityEngine"):
            self.warnings.append("未处理的 System 类型 %s" % n)
            return None
        return Kind("inline", td=td, name=td["name"], fields=self.serialized_fields(td, stack + (td["full"],)))

    def serialized_fields(self, td: dict, stack: Tuple[str, ...] = ()) -> List[Tuple[str, Kind, dict]]:
        """td（含游戏基类链，基类字段在前）的序列化字段 [(名字, Kind, 原始字段)]。"""
        key = td["full"]
        if key in self._fields_cache and not stack[:-1]:
            return self._fields_cache[key]
        out: List[Tuple[str, Kind, dict]] = []
        base = self.base_of(td)
        if base is not None and base["full"] not in ENGINE_BASES:
            if self.is_game(base):
                out.extend(self.serialized_fields(base, stack))
            elif not base["asm"].startswith(("mscorlib", "System")):
                self.warnings.append("%s 的基类 %s 是引擎类型，其序列化字段未展开" % (td["full"], base["full"]))
        out.extend(self.serialized_fields_own(td, stack))
        if not stack[:-1]:
            self._fields_cache[key] = out
        return out

    def serialized_fields_own(self, td: dict, stack: Tuple[str, ...] = ()) -> List[Tuple[str, Kind, dict]]:
        """只含 td 自己声明的序列化字段（不含基类）。引擎类型取全部实例字段。"""
        out: List[Tuple[str, Kind, dict]] = []
        engine = not self.is_game(td)
        for f in td["fields"]:
            if f["static"] or f["literal"] or f["name"] == "value__":
                continue
            if not engine and (f["readonly"] or f["notserialized"]):
                continue
            if not (engine or f["public"] or self.has_serialize_field(td, f["name"])):
                continue
            if "<" in f["name"]:
                continue
            k = self.classify(f["type"], stack)
            if k is None:
                continue
            out.append((f["name"], k, f))
        return out

    # ------------------------------------------------------------ 查找
    def find_class(self, name: str, ns: str = "", asm: str = "Assembly-CSharp") -> Optional[dict]:
        full = (ns + "." if ns else "") + name
        return self.by_asm_full.get((asm, full))
