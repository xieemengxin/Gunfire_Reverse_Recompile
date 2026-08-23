# m1logic4 内建模块完整清单

由 IDA 从 `m1logic4_dump.dll` 静态提取（imagebase 0x7FFBF3DE0000）。
RVA 相对模块基址，可直接用于其它加载基址。

`fmt` 取自函数内的 PyArg_ParseTuple 格式串；`?` 表示未能自动提取（多为关键字参数版本或函数边界未分析完）。

标志：VARARGS=METH_VARARGS, KW=METH_KEYWORDS, NOARGS=METH_NOARGS

---

## 模块级函数

### C_logic  (54 个, 表 @ RVA 0xDF8B50)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `Crash` | 0x94340 | VARARGS | `s` |
| `Message` | 0x94390 | VARARGS | `is` |
| `Output` | 0x94410 | VARARGS | `ss` |
| `OutputWithTime` | 0x94470 | VARARGS | `ss` |
| `GetDevices` | 0x944D0 | NOARGS | — |
| `GetPlatform` | 0x944F0 | NOARGS | — |
| `GetRunMask` | 0x94510 | NOARGS | — |
| `GetRunVersion` | 0x94520 | NOARGS | — |
| `GetBuildInfo` | 0x94530 | NOARGS | — |
| `GetCopyright` | 0x945F0 | NOARGS | — |
| `InitPyCallInfo` | 0x94680 | VARARGS | `iO` |
| `SetTimeoutLimit` | 0x94750 | VARARGS | `ii` |
| `SetFrameWaitTime` | 0x94800 | VARARGS | `I` |
| `SetLogicReadTimeout` | 0x94870 | VARARGS | `I` |
| `LocalSend` | 0x948C0 | VARARGS | `|i` |
| `GetLogicFrameTime` | 0x94960 | NOARGS | — |
| `PythonError` | 0x94970 | NOARGS | — |
| `SetErrorCallback` | 0x949D0 | VARARGS | `O` |
| `SetLogicFeature` | 0x94AD0 | VARARGS | `ii` |
| `PacketPrepare` | 0x94BB0 | VARARGS | `i` |
| `PacketAddBinaryS` | 0x94C10 | VARARGS | `y#i` |
| `PacketAddI` | 0x94C90 | VARARGS | `ii` |
| `PacketAddLong` | 0x94D30 | VARARGS | `Li` |
| `PacketAddS` | 0x94DD0 | VARARGS | ? |
| `PacketAddSL` | 0x94E90 | VARARGS | ? |
| `SetPacketData` | 0x94F80 | VARARGS | `y#` |
| `GetPacketData` | 0x95020 | NOARGS | — |
| `SetPacketDataForUnpack` | 0x95060 | VARARGS | `y#` |
| `GetCPacketData` | 0x950E0 | NOARGS | — |
| `UnpackBinaryString` | 0x95130 | VARARGS | `i` |
| `UnpackInt` | 0x95260 | VARARGS | `i` |
| `UnpackLong` | 0x95330 | VARARGS | `i` / `L` |
| `UnpackString` | 0x951C0 | VARARGS | `i` |
| `CreateLObject` | 0x95400 | VARARGS | `iO` / `i` |
| `CreateLPlayer` | 0x95530 | VARARGS | `iO` / `i` |
| `DeleteLObject` | 0x95660 | VARARGS | `i` |
| `GetLObject` | 0x95790 | VARARGS | `i` |
| `ClearLogicRead` | 0x95840 | VARARGS | ? |
| `DoCommand` | 0x95950 | VARARGS | `is|O` / `i` |
| `PacketSend` | 0x95F60 | VARARGS | `i|i` |
| `SendToPlayers` | 0x96060 | VARARGS | `O|ii` |
| `WorldBroadcast` | 0x96310 | VARARGS | `|ii` |
| `TimerCall` | 0x96530 | VARARGS | `iOIs` |
| `FindTimerCall` | 0x967D0 | VARARGS | `is` / `i` |
| `RemoveTimerCall` | 0x969A0 | VARARGS | `is` |
| `ClearTimerCall` | 0x96A70 | VARARGS | `i` |
| `SetResourcePackage` | 0x96B30 | VARARGS | `O` |
| `ClearResourceCache` | 0x96DA0 | VARARGS | `s` |
| `GetResourceCacheNum` | 0x96DF0 | NOARGS | — |
| `GameInit` | 0x96E00 | VARARGS | `ssisOO` |
| `GameLogin` | 0x96FB0 | VARARGS | `sssysi` |
| `GameRoleLogin` | 0x97040 | VARARGS | `sssy` |
| `GameAddRule` | 0x970B0 | VARARGS | `s` |
| `GameRelease` | 0x97220 | NOARGS | — |

### C_core  (1 个, 表 @ RVA 0xDF9230)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `SetFeature` | 0xA1600 | VARARGS | `ii` |

### C_customnet  (16 个, 表 @ RVA 0xDF9270)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `PacketVarInt` | 0xA1730 | VARARGS | `i` |
| `PacketPosInt` | 0xA17D0 | VARARGS | `O` |
| `PacketVarLong` | 0xA1970 | VARARGS | `L` |
| `UnpackVarInt` | 0xA1A40 | NOARGS | — |
| `UnpackPosInt` | 0xA1A70 | NOARGS | — |
| `UnpackVarLong` | 0xA1AF0 | NOARGS | — |
| `SetFloatPacketPrecision` | 0xA1BC0 | VARARGS | `ii` |
| `PacketFloat` | 0xA1C70 | VARARGS | `fi` |
| `UnpackFloat` | 0xA1D20 | VARARGS | `i` |
| `PacketPosFloat` | 0xA1E00 | VARARGS | `O` |
| `UnpackPosFloat` | 0xA1F60 | NOARGS | — |
| `PacketPosVector` | 0xA2020 | VARARGS | `O` |
| `UnpackPosVector` | 0xA21A0 | NOARGS | — |
| `UnpackMoveDisp` | 0xA2240 | NOARGS | — |
| `UnpackMoveCtrl` | 0xA2300 | NOARGS | — |
| `TransVarLong` | 0xA2540 | VARARGS | `L` |

### C_math  (37 个, 表 @ RVA 0xDF9490)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `fSinAngle` | 0xA2640 | VARARGS | `i` / `f` |
| `fCosAngle` | 0xA26A0 | VARARGS | `i` / `f` |
| `SinAngle` | 0xA2700 | VARARGS | `f` |
| `CosAngle` | 0xA2760 | VARARGS | `f` |
| `TanAngle` | 0xA27C0 | VARARGS | `f` |
| `CotAngle` | 0xA2820 | VARARGS | `f` |
| `IsZero` | 0xA2880 | VARARGS | `(fff)` |
| `IsPlaneZero` | 0xA2930 | VARARGS | `(fff)` |
| `Vec3Add` | 0xA29C0 | VARARGS | `(fff)(fff)` / `fff` |
| `Vec3Sum` | 0xA2A60 | VARARGS | `O` / `fff` |
| `Vec3Minus` | 0xA2B90 | VARARGS | `(fff)(fff)` / `fff` |
| `Vec3MulF` | 0xA2C30 | VARARGS | `(fff)f` / `fff` |
| `Vec3MulV` | 0xA2CC0 | VARARGS | `(fff)(fff)` / `fff` |
| `Vec3Mad` | 0xA2D60 | VARARGS | `(fff)(fff)f` / `fff` |
| `Vec3Normalize` | 0xA2E20 | VARARGS | `(fff)` / `fff` |
| `VectorDot2D` | 0xA2F10 | VARARGS | `(fff)(fff)` / `f` |
| `VectorDot3D` | 0xA2FA0 | VARARGS | `(fff)(fff)` / `f` |
| `VectorCross2D` | 0xA3040 | VARARGS | `(fff)(fff)` / `f` |
| `VectorCross3D` | 0xA30D0 | VARARGS | `(fff)(fff)` / `fff` |
| `CheckVector2Angle` | 0xA31A0 | VARARGS | `(fff)(fff)i` |
| `RotateAroundVector` | 0xA35B0 | VARARGS | `(fff)(fff)O` / `fff` |
| `RotateByEuler` | 0xA36D0 | VARARGS | `(fff)(iii)` / `fff` |
| `CalAngle2D` | 0xA3850 | VARARGS | `(fff)(fff)` / `i` |
| `CalAngle3D` | 0xA39A0 | VARARGS | `(fff)(fff)` / `i` |
| `CalRotate2D` | 0xA3B30 | VARARGS | `(fff)` / `i` |
| `Vec2DisplaceDir` | 0xA3CD0 | VARARGS | `(ff)(ff)f` |
| `Vec3DisplacePos` | 0xA3D50 | VARARGS | `(fff)(fff)f` / `fff` |
| `Vec3HorizonDisplacePos` | 0xA3EF0 | VARARGS | `(fff)(fff)f` / `fff` |
| `Vec3DisplaceDir` | 0xA4120 | VARARGS | `(fff)(fff)f` |
| `Vec3HorizonDisplaceDir` | 0xA41F0 | VARARGS | `(fff)(fff)f` / `fff` |
| `Vec2DestPosDir` | 0xA4320 | VARARGS | `(ff)(ff)fi` / `ff` |
| `Vec3DestPosDirPlane` | 0xA4450 | VARARGS | `(fff)(fff)fi` / `fff` |
| `Vec3DestPosDir` | 0xA45D0 | VARARGS | `(fff)(fff)fi` / `fff` |
| `Vec3MoveDirDisp` | 0xA4750 | VARARGS | `(fff)f` / `fff` |
| `Radians2Angle` | 0xA4840 | VARARGS | `(fff)` / `(iii)` |
| `GetLinePointDis` | 0xA48D0 | VARARGS | `dddddd` / `d` |
| `PosInOBB` | 0xA4A80 | VARARGS | ? |

### C_frscene  (6 个, 表 @ RVA 0xDF9950)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `SetMapResPath` | 0xA4D70 | VARARGS | `s` |
| `ReadFile` | 0xA4E30 | VARARGS | `ss` |
| `ReloadSceneRes` | 0xA4F90 | VARARGS | `i` |
| `LoadHotSceneRes` | 0xA5010 | VARARGS | `O` |
| `LoadHotPxSceneRes` | 0xA5180 | VARARGS | `O` |
| `ClearSceneRes` | 0xA52E0 | VARARGS | `i` |

### C_frgame  (19 个, 表 @ RVA 0xDF9A30)

| 函数 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `CalCRC` | 0xA5890 | VARARGS | `s#` / `i` |
| `IntSqrt` | 0xA5920 | VARARGS | `K` / `i` |
| `CalDistance` | 0xA5960 | VARARGS | `(fff)(fff)` / `f` |
| `CalDistance3D` | 0xA5A00 | VARARGS | `(fff)(fff)` / `f` |
| `CheckDistance` | 0xA5AC0 | VARARGS | `(fff)(fff)f` / `i` |
| `CheckDistance3D` | 0xA5B70 | VARARGS | `(fff)(fff)f` / `i` |
| `CalJumpPath` | 0xA5C40 | VARARGS | `(fff)(fff)ffiii` / `(fff)` |
| `SetLogicHeartbeat` | 0xA6160 | VARARGS | `O` |
| `SetCXXErrorCallback` | 0xA6250 | VARARGS | `O` |
| `SetGameTimeoutLimit` | 0xA6880 | VARARGS | `ii` |
| `ConnectToPvd` | 0xA6340 | VARARGS | `s|i` / `i` |
| `InitPxLayer` | 0xA6450 | VARARGS | `O` |
| `WritePxAllocTrace` | 0xA6920 | VARARGS | `s|i` |
| `InitGameCtrl` | 0xA6F70 | VARARGS | `fi` |
| `AddCtrlGame` | 0xA7160 | VARARGS | `i` |
| `PopCtrlGame` | 0xA71A0 | VARARGS | `i` |
| `TestDictArg` | 0xA6A10 | VARARGS | `|O` / `i` / `f` |
| `TestMemoryAlloc` | 0xA6CA0 | VARARGS | `i` |
| `SetTaskParams` | 0xA7300 | VARARGS | `fii` |

---

## 自定义类型

### C_math.Vec3  (11 个方法, type @ RVA 0xDFA920, basicsize=56)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `IsZero` | 0xBD700 | NOARGS | — |
| `IsFinite` | 0xBD750 | NOARGS | — |
| `IsNormalized` | 0xBD7C0 | NOARGS | — |
| `MagnitudeSquared` | 0xBD880 | NOARGS | — |
| `Magnitude` | 0xBD8B0 | NOARGS | — |
| `Dot` | 0xBD8F0 | VARARGS | `O` |
| `Cross` | 0xBD990 | VARARGS | `O` |
| `GetNormalized` | 0xBDA70 | NOARGS | — |
| `ToTuple` | 0xBDB20 | NOARGS | — |
| `Offset` | 0xBDB70 | VARARGS|KW | ? |
| `OffsetAt` | 0xBDE90 | VARARGS|KW | ? |

### C_frgame.CFrameGame  (70 个方法, type @ RVA 0xE25DE0, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `InitGame` | 0xA7460 | VARARGS | `i` |
| `GetFrameNum` | 0xA7550 | NOARGS | — |
| `Random` | 0xA7590 | VARARGS | `i` |
| `SetRandSeed` | 0xA7660 | VARARGS | `i` |
| `TimeStep` | 0xA76D0 | VARARGS | `f` |
| `InitPyCallInfo` | 0xA7720 | VARARGS | `iO` |
| `CreateObject` | 0xA7800 | VARARGS | `iO` / `i` |
| `SetPyFlag` | 0xA78B0 | VARARGS | `iii` |
| `GetObject` | 0xA7970 | VARARGS | `i|i` |
| `GetObjects` | 0xA7A30 | VARARGS | ? |
| `DeleteObject` | 0xA7B00 | VARARGS | `i` |
| `SetSide` | 0xA7C40 | VARARGS | `iI` |
| `TimerCall` | 0xA7D30 | VARARGS | `iOis` |
| `RemoveTimerCall` | 0xA7E50 | VARARGS | `is` |
| `FindTimerCall` | 0xA80B0 | VARARGS | `is` / `i` |
| `RemoveAllCallOut` | 0xA8290 | VARARGS | `i` |
| `GetPosition` | 0xA8350 | VARARGS | `i` / `fff` |
| `GetCenterPosition` | 0xA8350 | VARARGS | `i` / `fff` |
| `SetFacing` | 0xA8430 | VARARGS | `i(fff)` |
| `GetFacing` | 0xA8630 | VARARGS | `i` / `fff` |
| `SetEuler` | 0xA8710 | VARARGS | `i(fff)` |
| `GetEuler` | 0xA8850 | VARARGS | `i` / `fff` |
| `GetDirection` | 0xA8930 | VARARGS | `i` / `fff` |
| `GetLastPos` | 0xA8AD0 | VARARGS | `ii` / `fff` |
| `SetImmobilized` | 0xA8C20 | VARARGS | `ii` |
| `SetLimitMove` | 0xA91D0 | VARARGS | `i(fff)f` |
| `UnsetLimitMove` | 0xA92F0 | VARARGS | `i` |
| `Scene_Load` | 0xA93A0 | VARARGS | `iii|fO` / `i` |
| `Scene_Delete` | 0xA9660 | VARARGS | `i` |
| `Scene_LoadNavAreas` | 0xA9770 | VARARGS | `iO` |
| `Scene_Goto` | 0xA9960 | VARARGS | `ii(fff)` |
| `Scene_Walk` | 0xA9BC0 | VARARGS | `i(fff)|i` |
| `Scene_DelObject` | 0xA9EC0 | VARARGS | `i` |
| `Scene_RaycastMultiple` | 0xAA4F0 | VARARGS | `i(fff)(fff)i|O` / `i` / `fff` |
| `Scene_RaycastSingle` | 0xAAC40 | VARARGS | `i(fff)(fff)i|O` / `i` / `fff` |
| `Scene_RaycastAnyHit` | 0xAB150 | VARARGS | `i(fff)(fff)i|O` / `i` |
| `Scene_SweepMultiple` | 0xAB420 | VARARGS | `i(fff)f(fff)fi|O` / `i` / `fff` |
| `Scene_GroundDistance` | 0xABBF0 | VARARGS | `i(fff)f|ii` / `f` |
| `Scene_GroundDistanceX` | 0xABE90 | VARARGS | `i(fff)ff|ii` / `f` |
| `Scene_GetMapTile` | 0xAD400 | VARARGS | `iff` |
| `Scene_GetMapTri` | 0xAD4D0 | VARARGS | `iff` |
| `Scene_GetSize` | 0xAD5A0 | VARARGS | `i` / `fff` |
| `Scene_GetSpace` | 0xA9F90 | VARARGS | `i(fff)|(fff)` / `i` / `(fff)` |
| `Scene_IsDestPosAccessible` | 0xAA380 | VARARGS | `i(fff)(fff)|(fff)` |
| `Scene_GetAccessibleDestPos` | 0xAA180 | VARARGS | `i(fff)(fff)|(fff)` / `i` / `(fff)` |
| `Scene_GetSafePos` | 0xAD760 | VARARGS | `i(fff)` / `fff` |
| `Scene_IsSafePos` | 0xAD880 | VARARGS | `iO|O` |
| `Scene_GetSphereObjects` | 0xAC1B0 | VARARGS | `i(fff)fi|O` / `i` |
| `Scene_GetRectangleObjects` | 0xAC5B0 | VARARGS | `i(fff)(fff)(fff)i|O` / `i` |
| `Scene_GetSectorObjects` | 0xACB50 | VARARGS | `i(fff)(fff)fffi|O` / `i` |
| `Scene_GetCylinderObjects` | 0xAD000 | VARARGS | `i(fff)ffi|O` / `i` |
| `Scene_GetDisMap` | 0xAD9F0 | VARARGS | `iOfi|i` / `ii` / `f` |
| `Scene_GetTargetDisMap` | 0xADE20 | VARARGS | `iO|i` / `f` |
| `Scene_GetObjects` | 0xAE130 | VARARGS | `i|O` |
| `Scene_NavMeshRayCast` | 0xAE250 | VARARGS | `i(fff)(fff)` / `fff` |
| `Scene_RandomPointSectorInMesh` | 0xAE3A0 | VARARGS | `i(fff)(fff)ffff` / `fff` |
| `Scene_RandomPointPolyInMesh` | 0xAF930 | VARARGS | `iO` / `fff` |
| `Scene_GetAroundUnoccupiedPos` | 0xAFC90 | VARARGS | `i(fff)f|f` / `i` / `fff` |
| `Scene_CurvePathDataInMesh` | 0xAE5D0 | VARARGS | `i(fff)(fff)ifff` / `fff` |
| `Scene_SetModelArea` | 0xAEB80 | VARARGS | `i(fff)Oi` / `i` |
| `Scene_SetAreaCost` | 0xAEF20 | VARARGS | `iif` |
| `Scene_FlyNavFindPath` | 0xAFE70 | VARARGS | `i(fff)(fff)` / `fff` |
| `Scene_FlyRayCast` | 0xB00D0 | VARARGS | `i(fff)(fff)` / `fff` |
| `Scene_FlyRandomPointSector` | 0xB0480 | VARARGS | `i(fff)(fff)ffffff` / `fff` |
| `Scene_FlyGetSpace` | 0xB0CB0 | VARARGS | `i(fff)` / `i` / `(fff)` |
| `Scene_FlyGroundDistance` | 0xB0EC0 | VARARGS | `i(fff)f` / `f` |
| `Scene_FlyIsBlock` | 0xB1220 | VARARGS | `i(fff)` |
| `Scene_FlyGetInfo` | 0xB1480 | VARARGS | `i` / `fff` / `f` |
| `ChooseHidePosAndAttPos` | 0xAF020 | VARARGS | `ifOOO` / `fff` |
| `ChooseRangeHidePosAndAttPos` | 0xAF4A0 | VARARGS | `iffOOO` / `fff` |

### C_component.ComAttach  (5 个方法, type @ RVA 0xE25F70, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `C_UpdateAttachPos` | 0xBEB50 | VARARGS | ? |
| `E_Unstall` | 0xBEB60 | NOARGS | — |
| `E_AddAttach` | 0xBEBB0 | VARARGS | `i` |
| `E_DelAttach` | 0xBED50 | VARARGS | `f` |
| `E_GetAttachObj` | 0xBEDE0 | NOARGS | — |

### C_component.ComPhyCollider  (15 个方法, type @ RVA 0xE26130, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_Unstall` | 0xBEB60 | NOARGS | — |
| `E_SetContactOffset` | 0xC0130 | VARARGS | `f` |
| `E_SetRestOffset` | 0xC01E0 | VARARGS | `f` |
| `E_SetFilterData` | 0xC0290 | VARARGS | `ii` |
| `E_SetLocalPosition` | 0xC0420 | VARARGS | `(fff)` |
| `E_SetLocalPose` | 0xC0510 | VARARGS | `(fff)(fff)` |
| `E_SetEnableSimulation` | 0xC0650 | VARARGS | `i` |
| `E_SetEnableSceneQuery` | 0xC0700 | VARARGS | `i` |
| `E_SetTrigger` | 0xC07B0 | VARARGS | `i` |
| `E_IsEnableSimulation` | 0xC0860 | NOARGS | — |
| `E_IsEnableSceneQuery` | 0xC08E0 | NOARGS | — |
| `E_IsTrigger` | 0xC0960 | NOARGS | — |
| `C_OnTrigger` | 0xC09E0 | VARARGS | ? |
| `C_OnTriggerStatic` | 0xC0A10 | VARARGS | ? |
| `C_OnContact` | 0xC0A40 | VARARGS | ? |

### C_component.ComPhyRigidbody  (24 个方法, type @ RVA 0xE262D0, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_SetPosition` | 0xC1980 | VARARGS | `(fff)` |
| `E_SetLinearVelocity` | 0xC1A40 | VARARGS | `(fff)` |
| `E_SetLinearDamping` | 0xC1B00 | VARARGS | `f` |
| `E_SetAngularVelocity` | 0xC1BB0 | VARARGS | `(fff)` |
| `E_SetAngularDamping` | 0xC1C70 | VARARGS | `f` |
| `E_SetMaxContactImpulse` | 0xC1D20 | VARARGS | `f` |
| `E_SetMaxDepenetrationVelocity` | 0xC1DD0 | VARARGS | `f` |
| `E_SetDensity` | 0xC1E80 | VARARGS | `f` |
| `E_GetPosition` | 0xC1F30 | NOARGS | — |
| `E_GetLinearVelocity` | 0xC1FC0 | NOARGS | — |
| `E_GetAngularVelocity` | 0xC2050 | NOARGS | — |
| `E_GetMess` | 0xC20E0 | NOARGS | — |
| `E_SetEnableCCD` | 0xC2140 | VARARGS | `i` |
| `E_SetEnableGravity` | 0xC21F0 | VARARGS | `i` |
| `E_SetEnableSimulation` | 0xC22A0 | VARARGS | `i` |
| `E_SetKinematic` | 0xC2350 | VARARGS | `i` |
| `E_SetEnableCCDMaxContactImpulse` | 0xC2400 | VARARGS | `i` |
| `E_IsEnableCCD` | 0xC24B0 | NOARGS | — |
| `E_IsEnableGravity` | 0xC2530 | NOARGS | — |
| `E_IsEnableSimulation` | 0xC25B0 | NOARGS | — |
| `E_IsKinematic` | 0xC2630 | NOARGS | — |
| `E_IsEnableCCDMaxContactImpulse` | 0xC26B0 | NOARGS | — |
| `E_SetAccSpeed` | 0xC2730 | VARARGS | `(fff)` |
| `E_LockDirection` | 0xC27C0 | VARARGS | `(fff)` |

### C_component.ComFlyNavMove  (13 个方法, type @ RVA 0xE26470, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `C_UpdatePos` | 0xBEB50 | VARARGS | ? |
| `E_SetParams` | 0xC3100 | VARARGS | `ffff` |
| `E_SetSpeed` | 0xC3210 | VARARGS | `f` |
| `E_MovePos` | 0xC32D0 | VARARGS | `i(fff)` |
| `E_MoveDir` | 0xC3470 | VARARGS | `i(fff)|i` |
| `E_Stop` | 0xC3620 | NOARGS | — |
| `E_SetPathMode` | 0xC36C0 | VARARGS | `O` / `i` / `f` |
| `E_GetPathData` | 0xC3A00 | NOARGS | — |
| `E_GetPathDir` | 0xC3B90 | NOARGS | — |
| `E_IsStop` | 0xC3660 | NOARGS | — |
| `E_Disable` | 0xC3C80 | NOARGS | — |
| `E_Enable` | 0xC3CE0 | NOARGS | — |
| `E_Unstall` | 0xBEB60 | NOARGS | — |

### C_component.ComNavStay  (4 个方法, type @ RVA 0xE26600, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_SetParams` | 0xC4180 | VARARGS | `ff` |
| `E_Disable` | 0xC4240 | NOARGS | — |
| `E_Enable` | 0xC42A0 | NOARGS | — |
| `E_Unstall` | 0xBEB60 | NOARGS | — |

### C_component.ComPhyController  (7 个方法, type @ RVA 0xE26790, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_SetStepOffset` | 0xC4840 | VARARGS | `f` |
| `E_SetMoveBlockMask` | 0xC48D0 | VARARGS | `I` |
| `E_SetFlags` | 0xC4960 | VARARGS | `ii` |
| `E_MoveDisp` | 0xC4A20 | VARARGS | `(fff)|I` / `I` |
| `E_MoveTo` | 0xC4AD0 | VARARGS | `(fff)|I` / `I` |
| `E_SetPosition` | 0xC4BE0 | VARARGS | `(fff)` |
| `E_Unstall` | 0xBEB60 | VARARGS | ? |

### C_component.ComNavMove  (15 个方法, type @ RVA 0xE26920, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `C_UpdatePos` | 0xBEB50 | VARARGS | ? |
| `E_SetParams` | 0xC5ED0 | VARARGS | `ffffff|(fff)` |
| `E_SetSpeed` | 0xC5FD0 | VARARGS | `f` |
| `E_MovePos` | 0xC6060 | VARARGS | `i(fff)` |
| `E_MoveDir` | 0xC62C0 | VARARGS | `i(fff)|i` |
| `E_Stop` | 0xC6530 | NOARGS | — |
| `E_IsStop` | 0xC6570 | NOARGS | — |
| `E_SetPathMode` | 0xC65D0 | VARARGS | `O` / `i` / `f` |
| `E_GetPathData` | 0xC6A80 | NOARGS | — |
| `E_GetPathDir` | 0xC6C10 | NOARGS | — |
| `E_Disable` | 0xC4240 | NOARGS | — |
| `E_Enable` | 0xC42A0 | NOARGS | — |
| `E_KeepAwayRayCastPos` | 0xC6CE0 | VARARGS | `(fff)fffi` / `fff` |
| `E_GetFleeDestPos` | 0xC6E10 | VARARGS | `(fff)iffffi` / `fff` |
| `E_Unstall` | 0xBEB60 | NOARGS | — |

### C_component.ComFlyNavObstacle  (5 个方法, type @ RVA 0xE26AB0, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_SetSrouceInit` | 0xC7A70 | VARARGS | `i` |
| `E_SetModel` | 0xC7AE0 | VARARGS | `iO` |
| `E_UpdatePosition` | 0xC7BC0 | NOARGS | — |
| `E_Disable` | 0xC7C00 | NOARGS | — |
| `E_Enable` | 0xC7C60 | NOARGS | — |

### C_component.ComNavObstacle  (5 个方法, type @ RVA 0xE26C40, basicsize=24)

| 方法 | RVA | 标志 | 参数格式 |
|---|---|---|---|
| `E_SetSrouceInit` | 0xC83C0 | VARARGS | `i` |
| `E_SetModel` | 0xC8430 | VARARGS | `iO` |
| `E_UpdatePosition` | 0xC8530 | NOARGS | — |
| `E_Disable` | 0xC4240 | NOARGS | — |
| `E_Enable` | 0xC42A0 | NOARGS | — |

---

共 307 个 Python 可调用入口。
