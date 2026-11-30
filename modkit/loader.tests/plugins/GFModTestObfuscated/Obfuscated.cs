// 混淆检测的测试夹具：模仿混淆器留下的痕迹（只为让检测命中，没有任何混淆功能）。
using System;

[assembly: ConfusedBy("fixture")]

// 规则 obfuscator-marker：ConfuserEx 留下的标记特性
[AttributeUsage(AttributeTargets.Assembly)]
sealed class ConfusedByAttribute : Attribute
{
    public ConfusedByAttribute(string s) { }
}

// 规则 unprintable-names / metadata-anomaly 的夹具由 sdk/tests/test_obfuscation.py 对正常程序集打补丁生成（Roslyn 会去掉标识符里的格式字符，写不出来）

// 规则 calli：函数指针调用编译成 calli（混淆器的代理调用就是这种形态）
static unsafe class Calls
{
    static int One(int x) => x + 1;

    public static int Run(int v)
    {
        delegate*<int, int> f = &One;
        v = f(v); v = f(v); v = f(v); v = f(v); v = f(v); v = f(v);
        return v;
    }
}
