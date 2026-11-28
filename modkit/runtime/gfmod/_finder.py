# 从磁盘加载预编译模块的查找器。
# 只认两个前缀：gfmod（运行时本身）和 gfmods.<id>.*（各 mod 的 logic 目录）。
# 其它名字一律返回 None，游戏自己的导入不受影响。
import marshal
import os
import sys

import _frozen_importlib

MAGIC = b'\x33\x0d\x0d\x0a'   # 游戏 pyc 的魔数（3.6）
HEADER = 12                   # 魔数 + mtime + size
RUNTIME = 'gfmod'
MODS = 'gfmods'


class ModFinder(object):

    def __init__(self, runtime_dir, mods):
        self.m_Roots = {RUNTIME: os.path.join(runtime_dir, RUNTIME)}
        for dMod in mods:
            self.m_Roots[MODS + '.' + dMod['id']] = os.path.join(dMod['dir'], 'logic')

    def _locate(self, fullname):
        # -> (目录或 None, 文件或 None, 是否是包)；不归我们管返回 None
        if fullname == MODS:
            return (None, None, True)
        for sPrefix, sRoot in self.m_Roots.items():
            if fullname == sPrefix:
                sRel = ''
            elif fullname.startswith(sPrefix + '.'):
                sRel = fullname[len(sPrefix) + 1:].replace('.', os.sep)
            else:
                continue
            sBase = os.path.join(sRoot, sRel) if sRel else sRoot
            if os.path.isdir(sBase):
                sInit = os.path.join(sBase, '__init__.pyc')
                _reject_source(os.path.join(sBase, '__init__.py'))
                return (sBase, sInit if os.path.isfile(sInit) else None, True)
            _reject_source(sBase + '.py')
            if os.path.isfile(sBase + '.pyc'):
                return (None, sBase + '.pyc', False)
            raise ImportError('gfmod: module not found on disk: %s' % fullname, name=fullname)
        if fullname.startswith(MODS + '.'):
            raise ImportError('gfmod: unknown mod package: %s' % fullname, name=fullname)
        return None

    def find_spec(self, fullname, path=None, target=None):
        tFound = self._locate(fullname)
        if tFound is None:
            return None
        sDir, sFile, bPkg = tFound
        oSpec = _frozen_importlib.ModuleSpec(fullname, self, origin=sFile, is_package=bPkg)
        if bPkg:
            oSpec.submodule_search_locations = [sDir] if sDir else []
        oSpec.has_location = sFile is not None
        return oSpec

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        sFile = module.__spec__.origin
        if sFile is None:
            return
        module.__file__ = sFile
        exec(load_code(sFile), module.__dict__)


def _reject_source(sPath):
    # 目录里混进 .py 时，宁可报错也不能让游戏的源码加载器去碰它（compile 已被阉割）
    if os.path.isfile(sPath):
        raise ImportError('gfmod: source file not allowed in mod directory: %s' % sPath)


def load_code(sFile):
    with open(sFile, 'rb') as f:
        sData = f.read()
    if sData[:4] != MAGIC:
        raise ImportError('gfmod: bad pyc magic: %s' % sFile)
    return marshal.loads(sData[HEADER:])


def install(runtime_dir, mods):
    for oFinder in list(sys.meta_path):
        if isinstance(oFinder, ModFinder):
            sys.meta_path.remove(oFinder)
    oFinder = ModFinder(runtime_dir, mods)
    sys.meta_path.insert(0, oFinder)
    return oFinder
