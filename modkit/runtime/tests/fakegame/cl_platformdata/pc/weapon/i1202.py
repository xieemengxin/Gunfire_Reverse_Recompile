from .weapondata import CWeaponData


class CItem(CWeaponData):
    m_SID = 1202
    m_Name = 'Furnace'
    m_Type = 4
    m_bCanSell = 0
    m_ClassifyTag = [5]
    m_ItemAttr = {'Att': 14500}
    m_ComponentAttr = {'Bullet': {'MaxBullet': 9, 'BulletType': 4503},
                       'Perform': {'AttPerform': {0: (9202, 1, 0, 0)}},
                       'Hold': {'WarriorAttr': {'MoveSpeed': (0, 2000)}, 'HoldAction': None},     # 真游戏 1202：Enhance, Bullet, Perform, Hold, Snipe（没有 Inscription）
                       'Snipe': {'IsSupport': 0}}
