"""源模型入口的子网格规整；Unity FBX 导入会丢空材质槽，声明必须同步、保序。"""


def drop_empty(meshes, renderers=()):
    reports=[]
    for mesh in meshes:
        count=len(mesh['submeshes'])
        if count!=len(mesh['materials']):
            raise ValueError('网格 %s 的材质槽数与子网格数不一致'%mesh['name'])
        keep=[i for i,triangles in enumerate(mesh['submeshes']) if triangles]
        if not keep:
            raise ValueError('网格 %s 没有三角形'%mesh['name'])
        for renderer in renderers:
            if renderer.get('mesh',renderer['name'])!=mesh['name'] or 'materials' not in renderer:
                continue
            if len(renderer['materials'])!=count:
                raise ValueError('renderer %s 的 materials 数量与源子网格数不一致'%renderer['name'])
            renderer['materials']=[renderer['materials'][i] for i in keep]
        if len(keep)!=count:
            reports.append({'mesh':mesh['name'],'removed':[i for i in range(count) if i not in keep]})
            mesh['submeshes']=[mesh['submeshes'][i] for i in keep]
            mesh['materials']=[mesh['materials'][i] for i in keep]
    return reports
