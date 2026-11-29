// recompiler 的进程内封装：把 Python 源码编成游戏认的字节码（自定义 marshal，与 tools/m1logic_compile_custom_pyc.py 的产物逐字节相同）。
// 用的是 tools/m1logic_python3.6_win64/python36.dll（魔改 CPython 3.6.3 的 Windows 库形态，python.exe 只是它的薄壳）的 C API，
// 经显式绝对路径 LoadLibrary + GetProcAddress 绑定（不走 DllImport 的按名搜索，不会撞上别的 python36.dll；游戏自己的解释器是静态链接在 m1logic4.dll 里的，互不相干）。
//
// 约束（违反会崩进程，不是抛异常）：
//  * 只能在同一个线程里调用（建议主线程）。Py_InitializeEx 之后 GIL 由初始化它的线程持有，本类不做 GIL 切换。
//  * Py_InitializeEx 找不到标准库（encodings 等）会 Py_FatalError 直接 abort 整个进程，所以 Init 前先检查 DLL 与标准库目录都在、且含 encodings\__init__.py。
//  * 只写成 C# 5 能编的语法，这样离线宿主验证（hosttest/）能用 Windows 自带的 csc 编同一份源码。
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace GFMod.DevConsole
{
    public enum CompileMode
    {
        File = 257,     // Py_file_input：整段脚本（语句序列）
        Single = 256,   // Py_single_input：交互式一条语句；表达式的值会经 sys.displayhook 回显
        Eval = 258      // Py_eval_input：一个表达式
    }

    public class CompileException : Exception
    {
        public CompileException(string message) : base(message) { }
    }

    /// <summary>编译错误文本的纯托管格式化（可离线测试）。</summary>
    public static class ErrorText
    {
        /// <summary>仿 traceback.format_exception_only 对 SyntaxError 的输出。lineno / offset 取不到传 0；text 可为 null。</summary>
        public static string Syntax(string typeName, string msg, string filename, int lineno, int offset, string text)
        {
            StringBuilder sb = new StringBuilder();
            if (lineno > 0)
                sb.Append("  File \"").Append(filename).Append("\", line ").Append(lineno).Append('\n');
            if (!string.IsNullOrEmpty(text))
            {
                string line = text.TrimEnd('\n', '\r');
                string trimmed = line.TrimStart(' ', '\t');
                int cut = line.Length - trimmed.Length;
                sb.Append("    ").Append(trimmed).Append('\n');
                if (offset > 0)
                {
                    int col = Math.Max(0, offset - 1 - cut);
                    sb.Append("    ").Append(' ', col).Append("^\n");
                }
            }
            sb.Append(typeName).Append(": ").Append(msg);
            return sb.ToString();
        }

        public static string Generic(string typeName, string msg)
        {
            return string.IsNullOrEmpty(msg) ? typeName : typeName + ": " + msg;
        }
    }

    /// <summary>标准库目录的检查（Init 之前必做）。</summary>
    public static class LibCheck
    {
        public static readonly string[] Required = { "encodings\\__init__.py", "encodings\\utf_8.py", "encodings\\aliases.py", "codecs.py", "io.py", "abc.py" };

        /// <summary>缺什么返回一句话说明；齐了返回 null。dllPath / libDir 都要存在。</summary>
        public static string Missing(string dllPath, string libDir, Func<string, bool> fileExists)
        {
            if (!fileExists(dllPath)) return "缺少 " + dllPath + "（运行 gfmod install-devtools）";
            foreach (string rel in Required)
                if (!fileExists(Path.Combine(libDir, rel)))
                    return "缺少标准库文件 " + Path.Combine(libDir, rel) + "（运行 gfmod install-devtools）；缺它会让 Python 初始化直接中止整个进程，所以不初始化";
            return null;
        }
    }

    public sealed class Recompiler
    {
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void VoidW(IntPtr s);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void VoidI(int i);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void VoidP(IntPtr p);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void Void0();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr Compile5(IntPtr src, IntPtr filename, int start, IntPtr flags, int optimize);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr MarshalW(IntPtr o, int version);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int BytesAs(IntPtr o, out IntPtr buf, out IntPtr len);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr Ret0();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void Fetch(out IntPtr t, out IntPtr v, out IntPtr tb);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate void Normalize(ref IntPtr t, ref IntPtr v, ref IntPtr tb);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr GetAttr(IntPtr o, IntPtr name);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate IntPtr Obj1(IntPtr o);
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int Int0();
        [UnmanagedFunctionPointer(CallingConvention.Cdecl)] delegate int PutEnv(IntPtr name, IntPtr value);

        [DllImport("kernel32", CharSet = CharSet.Unicode, SetLastError = true)] static extern IntPtr LoadLibraryW(string path);
        [DllImport("kernel32", CharSet = CharSet.Ansi, SetLastError = true)] static extern IntPtr GetProcAddress(IntPtr module, string name);

        static Recompiler instance;
        static string initError;

        readonly IntPtr dll;
        Compile5 compile;
        MarshalW marshalWrite;
        BytesAs bytesAs;
        Void0 errClear;
        Ret0 errOccurred;
        Fetch errFetch;
        Normalize errNormalize;
        GetAttr getAttr;
        Obj1 objStr, unicodeUtf8;
        VoidP decRef, incRef;
        PutEnv putEnv;

        static readonly IntPtr envName = Utf8("M1LOGIC_CUSTOM_MARSHAL"), envOn = Utf8("1"), envOff = Utf8("");

        Recompiler(IntPtr dll) { this.dll = dll; }

        public static string InitError { get { return initError; } }
        public static Recompiler Instance { get { return instance; } }

        /// <summary>初始化（整个进程只做一次）。失败返回 null，原因在 InitError；成功后 Instance 可用。</summary>
        public static Recompiler Init(string dllPath, string libDir)
        {
            if (instance != null) return instance;
            string missing = LibCheck.Missing(dllPath, libDir, new Func<string, bool>(File.Exists));
            if (missing != null) { initError = missing; return null; }
            try
            {
                IntPtr h = LoadLibraryW(Path.GetFullPath(dllPath));       // 显式绝对路径
                if (h == IntPtr.Zero) { initError = "LoadLibrary 失败 " + dllPath + "（Win32 错误 " + Marshal.GetLastWin32Error() + "；缺 vcruntime140.dll？）"; return null; }
                Recompiler r = new Recompiler(h);
                r.Bind();
                r.Start(Path.GetFullPath(libDir));
                instance = r;
                return r;
            }
            catch (Exception e)
            {
                initError = "初始化 recompiler 失败: " + e.Message;
                return null;
            }
        }

        T Fn<T>(string name) where T : class
        {
            IntPtr p = GetProcAddress(dll, name);
            if (p == IntPtr.Zero) throw new InvalidOperationException("python36.dll 没有导出 " + name);
            return (T)(object)Marshal.GetDelegateForFunctionPointer(p, typeof(T));
        }

        void SetFlag(string name, int value)
        {
            IntPtr p = GetProcAddress(dll, name);
            if (p == IntPtr.Zero) throw new InvalidOperationException("python36.dll 没有导出 " + name);
            Marshal.WriteInt32(p, value);
        }

        void Bind()
        {
            compile = Fn<Compile5>("Py_CompileStringExFlags");
            marshalWrite = Fn<MarshalW>("PyMarshal_WriteObjectToString");
            bytesAs = Fn<BytesAs>("PyBytes_AsStringAndSize");
            errClear = Fn<Void0>("PyErr_Clear");
            errOccurred = Fn<Ret0>("PyErr_Occurred");
            errFetch = Fn<Fetch>("PyErr_Fetch");
            errNormalize = Fn<Normalize>("PyErr_NormalizeException");
            getAttr = Fn<GetAttr>("PyObject_GetAttrString");
            objStr = Fn<Obj1>("PyObject_Str");
            unicodeUtf8 = Fn<Obj1>("PyUnicode_AsUTF8");
            decRef = Fn<VoidP>("Py_DecRef");
            incRef = Fn<VoidP>("Py_IncRef");
            IntPtr crt = LoadLibraryW("ucrtbase.dll");
            IntPtr pe = crt == IntPtr.Zero ? IntPtr.Zero : GetProcAddress(crt, "_putenv_s");
            if (pe == IntPtr.Zero) throw new InvalidOperationException("找不到 ucrtbase!_putenv_s");
            putEnv = (PutEnv)Marshal.GetDelegateForFunctionPointer(pe, typeof(PutEnv));
        }

        void Start(string libDir)
        {
            // 忽略环境变量只在初始化期间：避免游戏进程里的 PYTHONHOME / PYTHONPATH 等影响我们；
            // 初始化完恢复，因为 M1LOGIC_CUSTOM_MARSHAL 要靠 getenv（Py_GETENV 受这个标志控制）读到，我们只在每次编译期间设它。
            SetFlag("Py_IgnoreEnvironmentFlag", 1);
            SetFlag("Py_NoSiteFlag", 1);
            SetFlag("Py_NoUserSiteDirectory", 1);
            SetFlag("Py_DontWriteBytecodeFlag", 1);
            SetFlag("Py_FrozenFlag", 1);
            IntPtr home = Marshal.StringToHGlobalUni(Path.GetDirectoryName(libDir.TrimEnd('\\', '/')) ?? libDir);   // 只是占位，路径由 Py_SetPath 决定；内存不释放（解释器持有指针）
            IntPtr path = Marshal.StringToHGlobalUni(libDir);
            Fn<VoidW>("Py_SetPythonHome")(home);
            Fn<VoidW>("Py_SetPath")(path);
            Fn<VoidI>("Py_InitializeEx")(0);          // 0：不装信号处理器
            SetFlag("Py_IgnoreEnvironmentFlag", 0);
        }

        static IntPtr Utf8(string s)
        {
            byte[] b = Encoding.UTF8.GetBytes(s);
            IntPtr p = Marshal.AllocHGlobal(b.Length + 1);
            Marshal.Copy(b, 0, p, b.Length);
            Marshal.WriteByte(p, b.Length, 0);
            return p;
        }

        static string FromUtf8(IntPtr p)
        {
            if (p == IntPtr.Zero) return "";
            int n = 0;
            while (Marshal.ReadByte(p, n) != 0) n++;
            byte[] b = new byte[n];
            Marshal.Copy(p, b, 0, n);
            return Encoding.UTF8.GetString(b);
        }

        string AttrStr(IntPtr obj, string name)
        {
            IntPtr n = Utf8(name);
            try
            {
                IntPtr a = getAttr(obj, n);
                if (a == IntPtr.Zero) { errClear(); return null; }
                IntPtr s = objStr(a);
                string r = null;
                if (s != IntPtr.Zero) { r = FromUtf8(unicodeUtf8(s)); decRef(s); } else errClear();
                decRef(a);
                return r;
            }
            finally { Marshal.FreeHGlobal(n); }
        }

        int AttrInt(IntPtr obj, string name)
        {
            string s = AttrStr(obj, name);
            int v;
            return s != null && int.TryParse(s, out v) ? v : 0;
        }

        string TakeError(string filename)
        {
            IntPtr t, v, tb;
            errFetch(out t, out v, out tb);
            errNormalize(ref t, ref v, ref tb);
            string typeName = t == IntPtr.Zero ? "Error" : (AttrStr(t, "__name__") ?? "Error");
            string text;
            bool syntax = typeName.EndsWith("SyntaxError") || typeName.EndsWith("IndentationError") || typeName.EndsWith("TabError");
            if (v == IntPtr.Zero) text = typeName;
            else if (syntax)
                text = ErrorText.Syntax(typeName, AttrStr(v, "msg") ?? "", AttrStr(v, "filename") ?? filename, AttrInt(v, "lineno"), AttrInt(v, "offset"), AttrStr(v, "text"));
            else
            {
                IntPtr s = objStr(v);
                string m = s == IntPtr.Zero ? "" : FromUtf8(unicodeUtf8(s));
                if (s != IntPtr.Zero) decRef(s); else errClear();
                text = ErrorText.Generic(typeName, m);
            }
            if (t != IntPtr.Zero) decRef(t);
            if (v != IntPtr.Zero) decRef(v);
            if (tb != IntPtr.Zero) decRef(tb);
            return text;
        }

        /// <summary>源码 -> marshal 字节（不含 pyc 头，可直接被游戏的 marshal.loads 读）。失败抛 CompileException，Message 是编译错误文本。
        /// 只能在同一个线程调用。</summary>
        public byte[] Compile(string source, string filename, CompileMode mode)
        {
            if (source == null) throw new ArgumentNullException("source");
            if (mode != CompileMode.File && !source.EndsWith("\n")) source += "\n";
            IntPtr src = Utf8(source), fn = Utf8(filename ?? "<console>");
            putEnv(envName, envOn);     // 编译与 marshal 都靠它切到游戏的格式；用完就删，不留在进程环境里
            try
            {
                IntPtr code = compile(src, fn, (int)mode, IntPtr.Zero, -1);
                if (code == IntPtr.Zero) throw new CompileException(TakeError(filename));
                // marshal 按引用计数决定写不写 FLAG_REF（计数 > 1 才写）。游戏的编译流程（marshal.dumps(code)）里 code 对象有调用方的一份额外引用，
                // 顶层 code 对象的头字节是 0xE3；这里手动多持一份，才与之逐字节一致。
                incRef(code);
                IntPtr blob = marshalWrite(code, 4);
                decRef(code);
                decRef(code);
                if (blob == IntPtr.Zero) throw new CompileException(TakeError(filename));
                IntPtr buf, len;
                if (bytesAs(blob, out buf, out len) != 0) { errClear(); decRef(blob); throw new CompileException("取不到 marshal 字节"); }
                byte[] result = new byte[(int)len];
                Marshal.Copy(buf, result, 0, result.Length);
                decRef(blob);
                return result;
            }
            finally
            {
                putEnv(envName, envOff);       // 空值 = 从环境里删除
                Marshal.FreeHGlobal(src);
                Marshal.FreeHGlobal(fn);
            }
        }
    }
}
