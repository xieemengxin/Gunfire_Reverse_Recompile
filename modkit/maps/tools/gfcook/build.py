"""在 Windows 上用 PhysX 官方源码（BSD 许可）把 gfcook.cpp 编成单个 exe（静态链接 Foundation + Common + GeomUtils + Cooking）。
用法（在已执行 vcvars64.bat 的命令行里）：python build.py <PhysX 源码根目录> <输出目录>
PhysX 源码根目录 = 含 physx\\source 与 pxshared 的目录，例如解压 https://github.com/NVIDIAGameWorks/PhysX/archive/refs/heads/4.1.zip 后的 PhysX-4.1。
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    px, out = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
    s = os.path.join(px, 'physx', 'source')
    obj = os.path.join(out, 'obj')
    os.makedirs(obj, exist_ok=True)
    incs = [os.path.join(px, 'physx', 'include'), os.path.join(px, 'pxshared', 'include')]
    for root in (os.path.join(px, 'physx', 'include'), os.path.join(px, 'pxshared', 'include')):
        for dp, dn, fn in os.walk(root):
            incs.append(dp)
    for name in ('foundation', 'common', 'geomutils', 'physxcooking', 'physxextensions', 'filebuf', 'fastxml'):
        for sub in ('include', 'src'):
            base = os.path.join(s, name, sub)
            if os.path.isdir(base):
                for dp, dn, fn in os.walk(base):
                    incs.append(dp)
    incs += [os.path.join(s, 'physx', 'include')]
    # PhysX 4.0 的 PsAllocator.h 写了 #include <typeinfo.h>（老 MSVC 头），新工具集没有：补一个转发头
    stub = os.path.join(out, 'stub')
    os.makedirs(stub, exist_ok=True)
    with open(os.path.join(stub, 'typeinfo.h'), 'w') as f:
        f.write('#include <typeinfo>\n')
    incs.append(stub)
    srcs = []
    for name in ('foundation', 'common', 'geomutils', 'physxcooking'):
        for dp, dn, fn in os.walk(os.path.join(s, name, 'src')):
            if os.sep + 'unix' in dp or 'android' in dp:
                continue
            for f in fn:
                if f.endswith('.cpp') and not any(x in f for x in ('UWP', 'DelayLoad', 'ModuleUpdateLoader')):
                    srcs.append(os.path.join(dp, f))
    srcs.append(os.path.join(HERE, 'gfcook.cpp'))
    defs = ['WIN32', 'WIN64', '_CRT_SECURE_NO_DEPRECATE', '_CRT_NONSTDC_NO_DEPRECATE', 'NDEBUG', 'PX_SUPPORT_PVD=0',
            'PX_PHYSX_STATIC_LIB', 'PX_COOKING', '_ALLOW_COMPILER_AND_STL_VERSION_MISMATCH']
    rsp = os.path.join(out, 'cl.rsp')
    with open(rsp, 'w') as f:
        f.write('/nologo /MP /O2 /EHsc /GR- /w /std:c++17\n')
        for d in defs:
            f.write('/D%s\n' % d)
        for i in dict.fromkeys(incs):
            f.write('/I"%s"\n' % i)
        f.write('/Fo"%s/"\n' % obj.replace('\\', '/'))
        for x in srcs:
            f.write('"%s"\n' % x)
        f.write('/link /OUT:"%s" ws2_32.lib user32.lib advapi32.lib\n' % os.path.join(out, 'gfcook.exe'))
    r = subprocess.run(['cl', '@' + rsp], cwd=obj)
    sys.exit(r.returncode)


if __name__ == '__main__':
    main()
