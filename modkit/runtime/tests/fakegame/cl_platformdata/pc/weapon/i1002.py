from .weapondata import CWeaponData


class CItem(CWeaponData):
    m_SID = 1002
    m_Name = 'Rifle'
    m_Type = 1
    m_ClassifyTag = [10, 11]
    m_CBFuncAction = 'Shoot'
    m_ComponentAttr = {
        'Bullet': {'BulletType': 4502, 'Speed': 10, 'Damage': {'Base': 5, 'Crit': 1}},
        'Fire': {'Rate': 3},
        'Perform': {'AttPerform': {0: (9002, 3, 200, 0), 1: (9002, 3, 125, 0)}},
        'Hold': {'WarriorAttr': {'MoveSpeed': (0, 0)}, 'HoldAction': None},       # 真游戏：Hold 在 Inscription 之前（铭刻组件构造时要它）
        'Snipe': {'IsSupport': 0},
    }
