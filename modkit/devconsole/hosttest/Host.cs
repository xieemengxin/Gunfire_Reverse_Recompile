// 离线宿主验证：不启动游戏，在 Windows 测试机上用 csc 编这个文件 + ../Recompiler.cs，加载 python36.dll，
// 初始化 -> 编译若干源码 -> 输出每个用例的 marshal 字节（十六进制，到文件）和编译错误文本。再与开发机上同一 recompiler 的产物逐字节比对（hosttest/compare.py）。
using System;
using System.IO;
using System.Text;
using GFMod.DevConsole;

class Host
{
    static int Main(string[] args)
    {
        // args: <dll> <libdir> <casesdir> <outdir>
        string dll = args[0], lib = args[1], cases = args[2], outDir = args[3];
        Directory.CreateDirectory(outDir);
        Recompiler r = Recompiler.Init(dll, lib);
        if (r == null) { Console.WriteLine("INIT FAIL: " + Recompiler.InitError); return 2; }
        Console.WriteLine("init ok");
        int bad = 0;
        foreach (string f in Directory.GetFiles(cases, "*.py"))
        {
            string name = Path.GetFileNameWithoutExtension(f);
            string src = File.ReadAllText(f, Encoding.UTF8);
            CompileMode mode = name.StartsWith("single_") ? CompileMode.Single : name.StartsWith("eval_") ? CompileMode.Eval : CompileMode.File;
            try
            {
                byte[] b = r.Compile(src, name + ".py", mode);
                File.WriteAllBytes(Path.Combine(outDir, name + ".bin"), b);
                Console.WriteLine("ok   " + name + " " + b.Length + " bytes");
            }
            catch (CompileException e)
            {
                File.WriteAllText(Path.Combine(outDir, name + ".err"), e.Message);
                Console.WriteLine("err  " + name + ": " + e.Message.Replace("\n", " | "));
                if (!name.StartsWith("bad_")) bad++;
            }
        }
        // 同一个解释器反复编译（第二次起不能出错 / 泄漏式崩溃）
        for (int i = 0; i < 200; i++) r.Compile("x = [i for i in range(10)]\n", "loop.py", CompileMode.File);
        Console.WriteLine("loop ok");
        return bad;
    }
}
