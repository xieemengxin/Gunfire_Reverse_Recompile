/*
 * 关卡 / 地图 / 挑战 相关的 DataHelper 表导出。
 * 写法沿用你现有的 dumpRoomChallenge()。
 *
 * 字段名是从 GameAssembly.dll 的 il2cpp.h 里核过的，不是猜的：
 *     struct DataHelper_LevelInfoData_Fields : Singleton_LevelInfoData__Fields {
 *         Dictionary<int, levelconfigdataclass>*                 m_LevelIDInfoDataDict;
 *         Dictionary<int, Dictionary<int, levelchoosedataclass>>* MIData;
 *     };
 *
 * 注意：IL2CPP 元数据里 Singleton<T> 只有 get_Instance（属性），GetInstance() 只有少数类有。
 * 如果某个表报「找不到 GetInstance」，把 .GetInstance() 换成 .Instance 即可。
 *
 * 对 web 编辑器最有用的三个（按优先级）：
 *   1. LevelInfo       —— 关卡 ID → 中文名，能把 1101005 显示成人话
 *   2. LevelChoose     —— 每层的关卡候选池，能回答「第一关可能是哪几张图」
 *   3. RoomChallenge   —— SpawnRule 里 func 11 ADDROOMCHALLENGE 的 param[0] 就是挑战 ID
 */

/* ---------------- 关卡 ---------------- */

/// 关卡 ID → { Name, DevName, LevelID, ModelID, HideLevelType, Info{序号: {Desc, IconPath, OrderCnt, Team}} }
/// 这是关卡总表，编辑器里把 levelconf 的数字关卡号翻译成中文名就靠它。
internal static void dumpLevelInfo()
{
    string filePath = Path.Combine(dumpPath, "LevelInfo.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.LevelInfoData.GetInstance().m_LevelIDInfoDataDict, Formatting.Indented));
        writer.Flush();
    }
}

/// 战场号 → 层 → { Layer, LobbyLevelID, MusicEffectID, MonsterMusicEffectID,
///                 BossLevelList{}, FightLevelInfo{序号: {LevelID, LevelConditions{}}} }
/// 每一层有哪些候选关卡、Boss 关是哪个。ChooseLevel 随机就是从这里挑的。
internal static void dumpLevelChoose()
{
    string filePath = Path.Combine(dumpPath, "LevelChoose.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.LevelInfoData.GetInstance().MIData, Formatting.Indented));
        writer.Flush();
    }
}

/// 战场号 → 关卡 → 附加信息（隐藏关等）。配合 GetHideLevelID 用。
internal static void dumpLevelAddition()
{
    string filePath = Path.Combine(dumpPath, "LevelAddition.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.LevelAdditionData.GetInstance().MIData, Formatting.Indented));
        writer.Flush();
    }
}

/// GM 面板能跳的关卡列表，按战场号分组。
internal static void dumpLevelGM()
{
    string filePath = Path.Combine(dumpPath, "LevelGM.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.LevelGMData.GetInstance().m_LevelGMDataDict, Formatting.Indented));
        writer.Flush();
    }
}

/* ---------------- 地图 ---------------- */

/// 地图 ID → 特效配置。
internal static void dumpMapEffect()
{
    string filePath = Path.Combine(dumpPath, "MapEffect.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.MapEffectData.GetInstance().m_Data, Formatting.Indented));
        writer.Flush();
    }
}

/// 被动地图（战场号 → 地图 → 配置）+ 地图 ID 映射表。
internal static void dumpPassiveMap()
{
    using (var writer = new StreamWriter(Path.Combine(dumpPath, "PassiveMap.json"), false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.PassiveMapData.GetInstance().PassiveMapDict, Formatting.Indented));
        writer.Flush();
    }
    using (var writer = new StreamWriter(Path.Combine(dumpPath, "PassiveMapID.json"), false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.PassiveMapData.GetInstance().MapIDDict, Formatting.Indented));
        writer.Flush();
    }
}

/* ---------------- 挑战 ---------------- */

/// 挑战点坐标 / 引导数据，key 是 string。
internal static void dumpChallengePos()
{
    string filePath = Path.Combine(dumpPath, "ChallengePos.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.ChallengePosData.GetInstance().data, Formatting.Indented));
        writer.Flush();
    }
}

/// 日常挑战：玩法条目 + 主题。两张表分开存。
internal static void dumpDayChallenge()
{
    using (var writer = new StreamWriter(Path.Combine(dumpPath, "PlayItem.json"), false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.DayChallengeData.GetInstance().m_PlayItemData, Formatting.Indented));
        writer.Flush();
    }
    using (var writer = new StreamWriter(Path.Combine(dumpPath, "PlayTheme.json"), false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.DayChallengeData.GetInstance().m_PlayThemeData, Formatting.Indented));
        writer.Flush();
    }
}

/* ---------------- 给画布加标注用 ---------------- */

/// 战场号 → PrefabID → 建筑数据。line json 里 initbuild/dynabuild 的 Prefab 就是这个 key，
/// 有了它画布上的方块能显示名字而不是一串数字。
internal static void dumpBuild()
{
    string filePath = Path.Combine(dumpPath, "Build.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.BuildData.GetInstance().MIData, Formatting.Indented));
        writer.Flush();
    }
}

/// 战场号 → NPC 数据。对应 line json 里 scenenpc.npc[].GlobalPrefab。
internal static void dumpFightNpc()
{
    string filePath = Path.Combine(dumpPath, "FightNpc.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.FightNpcData.GetInstance().m_FightNpcDataDict, Formatting.Indented));
        writer.Flush();
    }
}

/// 奖励 ID → 物品数据。mapinfo 的 rewardpos、SpawnRule 的 func 4 刷奖励 NPC 会引用。
internal static void dumpReward()
{
    string filePath = Path.Combine(dumpPath, "Reward.json");
    using (var writer = new StreamWriter(filePath, false, Encoding.UTF8))
    {
        writer.Write(JsonConvert.SerializeObject(DataHelper.RewardData.GetInstance().m_RewardDataDict, Formatting.Indented));
        writer.Flush();
    }
}

/* ---------------- 一把梭 ---------------- */

/// 上面全跑一遍。某一张表报错不影响其它表。
internal static void dumpLevelAll()
{
    void Try(string name, Action fn)
    {
        try { fn(); Debug.Log("[dump] " + name + " ok"); }
        catch (Exception e) { Debug.LogError("[dump] " + name + " 失败: " + e); }
    }

    Try("LevelInfo", dumpLevelInfo);
    Try("LevelChoose", dumpLevelChoose);
    Try("LevelAddition", dumpLevelAddition);
    Try("LevelGM", dumpLevelGM);
    Try("MapEffect", dumpMapEffect);
    Try("PassiveMap", dumpPassiveMap);
    Try("ChallengePos", dumpChallengePos);
    Try("DayChallenge", dumpDayChallenge);
    Try("Build", dumpBuild);
    Try("FightNpc", dumpFightNpc);
    Try("Reward", dumpReward);
    Try("RoomChallenge", dumpRoomChallenge);
}
