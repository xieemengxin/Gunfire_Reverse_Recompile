"""素材清单：模型键 -> 源 glb（相对素材根目录）、渲染网格目标三角数、贴图最大边长、原点方式。
素材根目录见 README（环境变量 GFTEMPLE_ASSETS 或 convert_models.py 的 --src）。尺度：这些 glb 的单位已经是米（索引里的 min/max 是 UE 厘米，
缩略图清单里的 size 是米，两者一致；对几个有已知尺寸的件逐个核对过：4m 的地砖、14m 高的佛塔），所以不缩放。
pivot：'base' = 包围盒底面中心为原点（缺省）；'center' = 包围盒中心。所有件的竖直方向是 +Y（Unity 约定）。
"""

# key: (glb 相对路径, 目标渲染三角数, 贴图最大边, pivot)
def M(glb, tris, tex=1024, pivot='base'):
    return dict(glb=glb, tris=tris, tex=tex, pivot=pivot)


MODELS = {
    # 建筑
    'hall':        M('建筑/01/SM_Temple_XuanShan.glb', 12000),
    'sidehall':    M('建筑/01/SM_Temple_XuanShan_c01.glb', 7000),
    'gate':        M('建筑/08/SM_CourtyardGate_03_c01.glb', 6000),
    'bridge':      M('建筑/08/SM_Bridge_01.glb', 4500),
    'wall_red':    M('建筑/01/SM_Temple_XuanShan_Wall_01_c04.glb', 400, 512),
    'wall_red_win': M('建筑/01/SM_Temple_XuanShan_Wall_01_c05.glb', 400, 512),
    'wall_low':    M('建筑/01/SM_Temple_XuanShan_Wall_01_c01.glb', 400, 512),
    'pillar':      M('建筑/08/SM_YFpillar_01_c01.glb', 300, 512),
    'brickwall':   M('建筑/11/SM_Podium_03_01_c01.glb', 1500, 512),
    'ground':      M('建筑/10/SM_Platform_Ground_01.glb', 200, 1024),
    'stairs':      M('建筑/10/SM_Platform_Floors_01.glb', 400, 512),
    'stair2':      M('物件/寺庙/SM_stair_01_c01.glb', 2500, 512),
    # 石栏
    'rail_a':      M('物件/寺庙/SM_StoneRailing_01_c02.glb', 900, 512),
    'rail_post':   M('物件/寺庙/SM_StoneRailing_01_c03.glb', 220, 512),
    'rail_b':      M('物件/寺庙/SM_StoneRailing_02_c03.glb', 330, 512),
    # 佛塔、佛像、摆件
    'stupa_big':   M('物件/寺庙/SM_Stupa_01.glb', 5000),
    'stupa_tall':  M('物件/寺庙/SM_Stupa_02.glb', 4000),
    'stupa3':      M('物件/寺庙/SM_Stupa_03_c01.glb', 2500, 512),
    'stupa3b':     M('物件/寺庙/SM_Stupa_03_c02.glb', 2000, 512),
    'stupa4':      M('物件/寺庙/SM_Stupa_04_C01.glb', 1500, 512),
    'stupa4b':     M('物件/寺庙/SM_Stupa_04_c02.glb', 1250, 512),
    'lion':        M('物件/寺庙/SM_Tangdaishizi_c01.glb', 3000, 512),
    'lantern':     M('物件/寺庙/SM_ShiDeng_01.glb', 1500, 512),
    'sutra_pillar': M('物件/寺庙/SM_ShiJingZhuang.glb', 3000, 512),
    'vat':         M('物件/寺庙/SM_Gang_01.glb', 2000, 512),
    'censer':      M('物件/寺庙/SM_xianglu_01.glb', 470, 512),
    'bell':        M('物件/寺庙/SM_Zhong_01.glb', 3000, 512),
    'drum':        M('物件/寺庙/SM_drum_01.glb', 2200, 512),
    'incense_table': M('物件/寺庙/SM_IncenseTable_02.glb', 3000, 512),
    'buddha':      M('物件/寺庙/SM_Buddha_01.glb', 5000, 1024),
    'buddha_mile': M('物件/寺庙/SM_mile_01.glb', 4000, 512),
    'buddha_lusena': M('物件/寺庙/SM_lushena_01.glb', 4000, 512),
    'venerable':   M('物件/寺庙/SM_Venerable_01.glb', 3500, 512),
    'tomb_a':      M('物件/寺庙/SM_Tombstone_01_c01.glb', 290, 512),
    'tomb_b':      M('物件/寺庙/SM_Tombstone_01_c02.glb', 28, 512),
    'crate':       M('物件/常见的/SM_Crate_01.glb', 1500, 512),
    'stage':       M('建筑/寺庙/02/SM_Muban_01.glb', 372, 512),
}
