from cl_only import ReadOnly

g_Hero = ReadOnly({205: 1, 220: 1})
g_PutHero = ReadOnly({205: 1, 220: 1})
g_InternalPutHero = ReadOnly([205, 220])
g_FormalPutHero = ReadOnly({205: 1, 220: 1})
g_Hero2HeroCareer = ReadOnly({205: [1302], 220: [1329, 1334]})
g_HeroCareer2Hero = ReadOnly({102: [205], 118: [220]})
g_Hero2HeroThrow = ReadOnly({205: [1410], 220: [1434, 1439, 1435]})
g_Hero2SpecialCareer = ReadOnly({220: [7777]})
g_DefaultHero = [205]
