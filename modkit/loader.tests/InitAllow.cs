// 初始化期读表检查（InitSafetyTests）的核对清单：每条写明依据 / 时机理由。新出现的命中不在这里就会让测试失败，逼着人去看一眼。
// 背景：插件 Load 时游戏的表还没就绪（DataMgr 没加载）。这时首次取 TableDataManager.Instance / Singleton<DataHelper.XData>.Instance
// 会跑 TableDataManager.Init 读全部表，读不到就 NRE，单例被提前建成空的、之后也不会重建——表现为启动报错退出（实机出过，见 StateManager 一条）。
using System.Collections.Generic;

static class InitAllow
{
    /// <summary>
    ///     已核对：类初始化（游戏的静态构造）会读表或建读表的对象。给它的任何方法打 Harmony 补丁都会在插件加载时先跑它的类初始化，
    ///     所以不能当补丁目标，也不能在初始化路径上碰它的成员。值 = 依据（IDA 地址）。
    /// </summary>
    public static readonly Dictionary<string, string> ClassInitReadsTables = new()
    {
        ["StateManager"] = "StateManager$$.cctor（0x1810b6220）在 0x1810b6340 建 defaultObject = new StateObject(0, …)；StateObject..ctor 在 0x1810b6a99 取 Singleton<StateData>.Instance"
                           + "（首次取经 TableDataManager.get_Instance 0x180be79e0 跑 Init 0x180be55a0 读全部表），0x1810b6ab0 再 GetStateData(0)（m_StateDataDict 为空时 0x180be2835 NRE）。"
                           + "实机：545be5cd 给 StateManager.AddState / DelState 打诊断补丁，插件加载即报 autosynchdata / statedata / GetStateData 连串 NRE 后退出",
    };

    /// <summary>已核对：静态构造里建了游戏对象（static readonly 的游戏类字段）、但不读表的补丁目标。值 = 依据。</summary>
    public static readonly Dictionary<string, string> ClassInitReviewed = new()
    {
    };

    /// <summary>
    ///     从初始化入口（插件 Load、静态构造、Install / Init、Harmony 的 Prepare / TargetMethod）可达、直接读表的方法（"类型::方法"），
    ///     核对过读表时表已就绪的。值 = 时机理由。插件 Load 与静态构造本身不能登记（它们就是加载期）。
    ///     靠一个"表已就绪"标志挡住的，理由里写 guard=类型::字段（如 guard=GFMod.Loader.Workshop::GameReady），检查会核对方法里真的读了它。
    /// </summary>
    public static readonly Dictionary<string, string> Reads = new()
    {
    };
}
