from .i1002 import CItem as _Rifle
from .weapondata import CWeaponData


class CItem(CWeaponData):
    m_SID = 1003
    m_Name = 'Rifle2'
    m_Type = 1
    m_ClassifyTag = [10]
    # 与 1002 共用同一个 dict 对象（游戏里常见的共享配置）
    m_ComponentAttr = _Rifle.m_ComponentAttr
