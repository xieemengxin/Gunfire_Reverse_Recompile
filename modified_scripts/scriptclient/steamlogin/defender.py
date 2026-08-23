# Path: converted/converted_data3/scriptclient/steamlogin/defender.pyc
# RelativePath: scriptclient/steamlogin/defender.pyc
#
# 改动：Python 侧反外挂客户端的 bypass。原文件其余部分逐字未动。
#
# 为什么必须在这里改：
#   IL2CPP 侧（Game.SecurityManager / DYPublic.Supportmgr.EPStableManager）是一条链，
#   Harmony 能封住。但登录服务器会通过 RPC 直接调 net.R_LSOpenDefender，把这个
#   Python 侧的 CDefender 拉起来，走 C_logic.* 直连 EPStable native SDK ——
#   跟 IL2CPP 那条完全并行，Harmony 一个字节都碰不到。
#
#   实测证据（m1logic4_dump.dll 运行时堆残留，off 0xEA4EB1）：
#       [21:40:49:247] FILE[eplogic]: addrule:ruleName:lm;ruleType:title;titles:懒喵修改器; result:4
#   规则确实注册进 SDK 了，AddScanRule 的 Harmony prefix 从未拦到过它。
#
#   上报也绕开了：EpCallback -> net.GS2CGameInfo1 -> 协议 177 子命令 11
#   -> duonet.netfunc.LocalSend()，Python 侧直接发包。
#
# 闪退终点是 C_logic.Crash(sReason)，日志形如：
#       FILE[os]:      DefenderPunish          <- sReason
#       FILE[safesdk]: [Warn]crash done        <- SDK 收尾
# 带 [Warn] 和 "done" 说明是受控退出而非 native 强杀，所以能从 Python 侧拦。

from cllib.lib_only import CHANNEL_STEAM, CHANNEL_WEGAME, CHANNEL_ZHANMENG
from only import CreateObject, CBaseObject
from myutil.logging import ArchiveLog
import cllib.lib_flag as lib_flag
import C_logic
import json
import time
from . import net

# ============================== bypass 开关 ==============================
# 改完要重新 repack data3.fls 才生效。
_CFG = {
    # 拦 C_logic.Crash —— 防闪退的兜底。关掉它前面几项就都失去意义了，建议常开。
    'block_crash': 1,

    # AddRule 空转，不向 SDK 注册那 11 条窗口标题规则。
    # 注意：BepInEx 的检测不在这 11 条里（它们只匹配修改器窗口标题），
    # 所以这一项挡的是"同时开着 CE/WeMod"的情况，不是 BepInEx 本身。
    'empty_rule': 1,

    # 拦 EpCallback / EpScannerCallback 的上报。
    # 默认 0 = 只记录、照常上报。这样服务器仍会下发惩罚代码，配合已装的
    # hotfix dumper 正好能把惩罚代码抓下来 —— 反正 Crash 已经被拦住了。
    # 想彻底断掉上报就改成 1，代价是拿不到情报。
    'block_report': 0,

    # 不调 C_logic.GameLogin（那个传 944 字节加密 sConfig 的调用）。
    # 风险较高：服务器可能因为收不到 SDK 握手而判客户端异常。默认关。
    'skip_sdk_login': 0,

    # 不调 C_logic.GameInit，SDK 完全不初始化。风险最高，默认关。
    'skip_sdk_init': 0 }


def _BypassLog(sMsg):
    try:
        print('[defender bypass] %s' % (sMsg,))
    except Exception:
        pass


def _InstallCrashGuard():
    """把 C_logic.Crash 换成只记录、不执行的版本。

    惩罚代码走的是 `import C_logic; C_logic.Crash(sReason)`，那是一次普通的
    模块属性查找，所以替换模块对象上的属性就拦得住。
    幂等：重复 import 不会二次包装；原函数存到 _g_RealCrash 留条后路。
    """
    try:
        if getattr(C_logic, '_g_CrashGuarded', 0):
            return
        oReal = getattr(C_logic, 'Crash', None)
        if oReal is None:
            _BypassLog('C_logic 没有 Crash 属性，跳过')
            return

        def _GuardedCrash(*args, **kwargs):
            _BypassLog('拦下 C_logic.Crash%r —— 已阻止进程退出' % (args,))
            # 调用栈能直接指出惩罚代码长什么样，比什么都值钱
            try:
                import traceback
                traceback.print_stack()
            except Exception:
                pass
            return None

        C_logic.Crash = _GuardedCrash
        C_logic._g_RealCrash = oReal
        C_logic._g_CrashGuarded = 1
        _BypassLog('C_logic.Crash 已接管')
    except Exception as e:
        _BypassLog('接管 C_logic.Crash 失败: %r' % (e,))


if _CFG['block_crash']:
    _InstallCrashGuard()
# ========================================================================

g_ScanRule = {
    'yixiu': '一修大师',
    'wemod': 'WeMod',
    'fengling': 'Gunfire Reborn Early Access Plus',
    'xiugaiqi': '枪火重生修改器',
    'ce': 'Cheat Engine',
    'gb': 'GameBuff',
    'mw': '喵玩',
    'nc': 'NeoCell',
    'fengling1.0': 'Gunfire Reborn v1.0-v202',
    'fengling1.0CN': '《枪火重生》 v1.0-v202',
    'lm': '懒喵修改器' }

def GetConfig():
    return 'JWrZueJcEI0SEWuKie/JAgCZKcYc6COqV+EjqY3pnmKaiEhG6zOfVh6dQFBiwxa3n3lm2cNYH79jg/GiHDNCaoWnqf5JcH3bZhZ7Skz0X0qM2o+QNTo6/quJhFFb+J8qVxq7KJd5n9gUZQqqxQXT2ejVMj1iHnwxgpRFfnD8jwh0QclCxbby6zgRNzqc31vn8cigjjTYtbOQ2/zrcTPdmB7dArF7Ib/PL2QH49uMh3UptoDJbVUtivB1GMflWBMulHo4Dqg1AFmknmYdmaR5lGh1afzlg84DsQf5FWFjWZq7gngdx8GuG3KTGEDyhQSdZhFkGLM6Zp56s+PRwb0XIBgaeMLFTnY9UkLq3OFcuSSJ9FC5ojjGQ/T238Yn1UwTwX+o+vBug+MM5Hu81O4fYN5pnCbRsIUk0tMtT3nlWONxAmXLlzbnpwmz7kUh3UUpyc6Xz7tAG55+bA5pyBrVT/qF4/a/NJQjd7YHhqM2JclqkqGbIyQSKnYhg2F/xVmiXBoR1jrY2NHT9890D+uZMmZB6byAs5gITCtTAxIJUAkeHQaTse9LbEI7hrmTJtLx+tXUmJzonrz8dy88W/YjYFIqWSssu5NfPSMYulkSXAIi+7P065qnXxw5nUccut8C+lDlJ4cY+YoVA3DJ+z3NxsHfczb+ctGTKUiP4BmIcc7bTzxu+NGYTcBEYHheD/SMxZhAGeArZowAFfF2imAgtM+x3btoUXuNlAIMZHaX601GmhziictZCUPNovx0DxqR+91m41kc0wH4xIeDiyQ0THMfCKxXmGjARYQGbgwuSeLVu6Td5hwcL2AwA/6XcS+H4pU7/RENH2z0ztBwtg/MwSkHG3Yzx5hxpldUjPL5hLQS+pA/v9sNwkBe1q7iB6k68ValpEEf8wFyj4RRsHrRwTyC+pthWd6zrd9WMgHW9RmbXK5HXRNHJjNNSeByJ/CU2gyg35S8NPArXt4CdqEdDso/2VjJUNxIqPrPhK0Ma7mnmuJCa5n9JfSl6K3gj72Pc/nxBypUWH7WJDbt9ujYxUhI/Ngvif0MEz9lpbbgD/HPzoVAWQdNrq4JNR8xsXKYPv1Lymay6XisXKl+FfRjIohgG0GeAY9HZJTFuxmZwJKJxi/7uuTqLIBqR6YaFmeoMUEJCJhw9kuBYqR8mMJ+kd7LN5r5BrKXJ+VR8utTnNaGQxiNyGVc6AdeYl6BhhniIWh09vhZThulVAXRAgHtoTONIaMcmL4BoIxjqZ9MW04='


def EpCallback(iCode, sDesc):
    _BypassLog('EpCallback code=%r desc=%r' % (iCode, sDesc))
    if _CFG['block_report']:
        _BypassLog('  ^ 已拦截，未上报')
        return
    net.GS2CGameInfo1(iCode, sDesc)


def EpScannerCallback(sResult):
    _BypassLog('EpScannerCallback result=%r' % (sResult,))
    if _CFG['block_report']:
        _BypassLog('  ^ 已拦截，未上报')
        return
    net.GS2CGameInfo2(sResult)


class CDefender(CBaseObject):
    m_NetMode = 2
    
    def __init__(self):
        iID = CreateObject(0, {
            'object': self })
        super().__init__(iID)
        self.m_Inited = False

    
    def Heartbeat(self):
        self.Remove_Call_Out('Heartbeat')
        self.Call_Out(self.Heartbeat, 60, 'Heartbeat')
        self.AddRule()

    
    def GameInit(self, sBuildID, iOverSea):
        sSdkId = self.GetGameSDKID(iOverSea)
        ArchiveLog.Debug('gameinit %s %s %s' % (sBuildID, iOverSea, sSdkId))
        dInit = { }
        if _CFG['skip_sdk_init']:
            _BypassLog('跳过 C_logic.GameInit —— SDK 未初始化')
        else:
            C_logic.GameInit(sSdkId, sBuildID, iOverSea, json.dumps(dInit, ensure_ascii = False), EpCallback, EpScannerCallback)
        self.AddRule()
        self.Call_Out(self.Heartbeat, 60, 'Heartbeat')

    
    def AddRule(self):
        ArchiveLog.Debug('addrule')
        if _CFG['empty_rule']:
            _BypassLog('AddRule 空转，未注册任何规则（原本 %d 条）' % len(g_ScanRule))
            return
        for k, v in g_ScanRule.items():
            C_logic.GameAddRule(f'''ruleName:{k};ruleType:title;titles:{v};''')
        

    
    def GameLogin(self, pid, sUserName, iAccountID, iServerID, sBuildID, iOverSea):
        net.GS2CGameInfo3()
        dExtra = {
            'level': '',
            'role_name': sUserName,
            'account_name': '',
            'login_time': str(int(time.time())) }
        sExtra = json.dumps(dExtra, ensure_ascii = False).encode('gbk', 'ignore')
        if not self.m_Inited:
            self.m_Inited = True
            self.GameInit(sBuildID, iOverSea)
            sConfig = GetConfig()
            if _CFG['skip_sdk_login']:
                _BypassLog('跳过 C_logic.GameLogin')
            else:
                C_logic.GameLogin(str(pid), str(iAccountID), str(iServerID), sExtra, sConfig, self.m_NetMode)
        elif _CFG['skip_sdk_login']:
            _BypassLog('跳过 C_logic.GameRoleLogin')
        else:
            C_logic.GameRoleLogin(str(pid), str(iAccountID), str(iServerID), sExtra)

    
    def GameRelease(self):
        self.m_Inited = False
        C_logic.GameRelease()

    
    def GetGameSDKID(self, iOverSea):
        iPlatform = lib_flag.g_PCChannel
        if iPlatform == CHANNEL_ZHANMENG:
            return '566f78a483be4065a854e65d833b63f8'
        if iPlatform == CHANNEL_WEGAME:
            return '74166f3c9c3842eca4575b3ce5584186'
        if iPlatform == CHANNEL_STEAM:
            if iOverSea:
                return '657c11d4fa2f49278c010eb3a848e1c1'
            return '75b0779405ff4d95a49c5871bdc71306'
        return ''


if 'g_Defender' not in globals():
    g_Defener = None

def GetDefender():
    global g_Defener
    if not g_Defener:
        g_Defener = CDefender()
    return g_Defener
