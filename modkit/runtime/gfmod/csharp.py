# gfmod.csharp：与本 mod 的 C# 插件通信（from gfmod import csharp）。见 modkit/docs/csharp_plugins.md。
#   csharp.send(英雄, "频道", 数据, to="self"|"all")      -> 插件 ctx.Logic.On("频道", m => …)（m.Json 是数据的 JSON）
#   @csharp.on("频道")
#   def handler(ev): ev.player / ev.data / ev.reply(数据)   <- 插件 ctx.Logic.Send("频道", json)
# mod id 取调用处所在的 gfmods.<id> 模块（也可以传 mod="<id>"）。自定义节点用 node.Custom（见 gfmod.node）。
from . import _csharp

__all__ = ['send', 'on', 'Message']

Message = _csharp.Message


def send(who, channel, data=None, to='self', mod=None):
    return _csharp.send(who, channel, data, to, mod or _csharp._caller_mod(2))


def on(channel, mod=None):
    return _csharp.on(channel, mod or _csharp._caller_mod(2))
