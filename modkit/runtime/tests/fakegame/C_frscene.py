import C_logic

FILES = {}      # (资源名, 文件名) -> bytes：假的"包里有什么"，按资源包表里登记的键来读


def ReadFile(sFile, sResource):
    if sFile not in C_logic.g_Table:
        raise Exception('not in table: %s' % sFile)
    return FILES.get(sFile, b'\x80\x81xx')
