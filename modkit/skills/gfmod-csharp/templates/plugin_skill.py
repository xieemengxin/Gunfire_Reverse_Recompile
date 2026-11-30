from gfmod import node, skill


# 自定义节点：客户端由 C# 插件（plugin/Plugin.cs 的 MyNode）驱动，命中由插件上报、这里核对后结算
@skill(sid=9852, key="Z", cooldown=3.0, name={"SimpleCN": "插件技能", "English": "Plugin Skill"})
class PluginSkill:
    class Strike(node.Custom("strike", power=1.0)):
        time = 1.0
        max_hits = 3

        @classmethod
        def Hit(cls, skill):
            cls.deal(skill, int(30000 * cls.args(skill)["power"]))
