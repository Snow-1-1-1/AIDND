"""Verified character spans of printed sections in the two installed local PDF editions.

Ranges use physical page, inclusive start and exclusive end in pages.text.
Regenerate with .aidm/rule-section-sources/generate.py after inspecting the edition.
"""

RANGES = {
    "phb:r33-0": ((33, 0, 377),),  # 氏族之傲Self-Sufficient Clans
    "phb:r132-805": ((132, 805, 1688), (133, 0, 113)),  # 公会行当Guild Business
    "phb:r159-230": ((159, 230, 637), (159, 849, 979)),  # 服务Services
    "phb:r159-638": ((159, 638, 848),),  # 服务 Services
    "phb:r185-1443": ((185, 1443, 1795), (186, 0, 120)),  # 第三人称扮演Descriptive Approach to Roleplaying
    "dmg:r10-0": ((10, 0, 638),),  # 神系范例 A Sample Pantheon
    "dmg:r13-1096": ((13, 1096, 1341),),  # 本地特色 Local Color
    "dmg:r15-857": ((15, 857, 1051), (15, 1292, 2151), (16, 0, 1684)),  # 政治形式 Forms of Government
    "dmg:r15-1052": ((15, 1052, 1291),),  # 政治形式 Forms of Government
    "dmg:r19-224": ((19, 224, 716),),  # 提升声望 Gaining Renown
    "dmg:r19-1880": ((19, 1880, 2387),),  # 派系内阶级的范例 Examples of Faction Ranks
    "dmg:r21-1182": ((21, 1182, 1681),),  # 复活死者 Bringing Back the Dead
    "dmg:r28-1805": ((28, 1805, 2293),),  # 投入故事 Immersive Storytelling
    "dmg:r29-956": ((29, 956, 1372),),  # 角色姓名 Character Names
    "dmg:r35-0": ((35, 0, 320),),  # 第2 章：创建整个多元宇宙Creating a Multiverse
    "dmg:r36-348": ((36, 348, 757),),  # 世界树 The World Tree
    "dmg:r36-954": ((36, 954, 2338),),  # 其他版本 Other Visions
    "dmg:r38-1545": ((38, 1545, 1707),),  # 彩池 Color Pools
    "dmg:r39-1013": ((39, 1013, 1481),),  # 以太位面 Ethereal Plane
    "dmg:r41-676": ((41, 676, 939),),  # 时间扭曲 Time Warp
    "dmg:r43-0": ((43, 0, 1171),),  # 气之位面 Plane of Air
    "dmg:r44-0": ((44, 0, 970),),  # 火之位面 Plane of Fire
    "dmg:r44-1341": ((44, 1341, 2451), (45, 0, 362)),  # 水之位面
    "dmg:r45-363": ((45, 363, 1294), (45, 1718, 2064)),  # 外层位面 Outer Planes
    "dmg:r45-1295": ((45, 1295, 1717),),  # 外层位面 Outer Planes
    "dmg:r49-2052": ((49, 2052, 2251),),  # 幼虫 Larva
    "dmg:r50-890": ((50, 890, 2452), (51, 0, 2144)),  # 九个层级 The Nine Layers
    "dmg:r53-444": ((53, 444, 857),),  # 半位面 Demiplanes
    "dmg:r58-970": ((58, 970, 1215),),  # 1. 从一名反派开始Start with a Villain
    "dmg:r65-703": ((65, 703, 1868),),  # 随机遭遇 Random Encounters
    "dmg:r66-0": ((66, 0, 417),),  # 随机遭遇检定 Checking for Random Encounters
    "dmg:r70-1267": ((70, 1267, 1377),),  # 角色资料 NPC Statistics
    "dmg:r76-620": ((76, 620, 797),),  # 地下城 Dungeons
    "dmg:r80-1924": ((80, 1924, 2169),),  # 黄霉菌 Yellow Mold
    "dmg:r89-1629": ((89, 1629, 2005),),  # 空运及水运载具 Airborne and Waterborne Vehicles
    "dmg:r93-0": ((93, 0, 618),),  # 滚石 Rolling Sphere
    "dmg:r99-0": ((99, 0, 186),),  # 受训升级 Training to Gain Levels
    "dmg:r99-187": ((99, 187, 303),),  # 受训升级 Training to Gain Levels
    "dmg:r127-624": ((127, 624, 1064),),  # 死亡化身 Avatar of Death
    "dmg:r130-2122": ((130, 2122, 2264),),  # 巨苍蝇 Giant Fly
    "dmg:r133-1427": ((133, 1427, 2513),),  # 吟游诗人乐器 Instrument of the Bards
    "dmg:r135-0": ((135, 0, 970),),  # 收妖瓶 Iron Flask
    "dmg:r139-1173": ((139, 1173, 1736),),  # 次元洞 Portable Hole
    "dmg:r141-489": ((141, 489, 1718),),  # 夸尔羽符 Quaal's Feather Token
    "dmg:r150-0": ((150, 0, 919),),  # 威力法杖 Staff of Power
    "dmg:r159-0": ((159, 0, 622),),  # 月刃 Moonblade
    "dmg:r162-487": ((162, 487, 2075),),  # 矮人王圣斧 Axe of The Dwarvish Lords
    "dmg:r164-650": ((164, 650, 2434), (165, 0, 535)),  # 维克那法眼和魔掌 Eye and Hand of Vecna
    "dmg:r166-953": ((166, 953, 2312), (167, 0, 414)),  # 奥喀斯之杖 Wand of Orcus
    "dmg:r174-320": ((174, 320, 415),),  # 属性检定 Ability Checks
    "dmg:r182-1946": ((182, 1946, 2113), (183, 0, 143)),  # 公开名单 Visible List
    "dmg:r186-1340": ((186, 1340, 1641),),  # 开始追逐 Beginning a Chase
    "dmg:r199-306": ((199, 306, 496),),  # 选项1：好个转折What a Twist!
    "dmg:r210-0": ((210, 0, 437),),  # 从零开始创建Creating NPCs from Scratch
    "dmg:r210-438": ((210, 438, 2741),),  # 非玩家角色特性 NPC Features
    "dmg:r214-763": ((214, 763, 1249),),  # 限制门槛 Restricting Class Access
    "dmg:r215-198": ((215, 198, 886),),  # 变体：法术值Spell Points
    "dmg:r217-386": ((217, 386, 611),),  # 起始区域 Starting Area
    "dmg:r217-612": ((217, 612, 937),),  # 起始区域 Starting Area
    "dmg:r218-369": ((218, 369, 494),),  # 房间 Chambers
}

PAGE_DIGESTS = {
    ("dmg", 10): "33dc826b08649211a078c9a497231a77a5c83cd2252caaa807a0b208499c9438",
    ("dmg", 13): "80f8e4d04641fad2f53a1e333e127e4419db4c1831c7707578ab6ccb43b29c5c",
    ("dmg", 15): "5932ea57c637522e22a95f762f75b93de8da9b952bcf2e9acfeffae8dcdd0ae2",
    ("dmg", 16): "73c906ded39b41be430b3ac4350fa6fbe41787fa257d9a4e064787e1b79efad4",
    ("dmg", 19): "888f495e6f067f62edb96115a392bbf996111f034267687e84e0f82177adab57",
    ("dmg", 21): "23fe16a5c8447bc1a1c7dc34edefd072acfbc577e2961b07500092481c6ba625",
    ("dmg", 28): "30447214b251250740b56a9aeef4ff580a2c8fa6a9284afe5883be3323464dfe",
    ("dmg", 29): "7a6338c9ef32a495ddb26f111ac605f61064853ea1e2b860eb1c4f5164490c03",
    ("dmg", 35): "979dc5725fd3b2ee4112f4b7ccd95d08834a38bb624da12392b999f429231175",
    ("dmg", 36): "0afebcf5089951bfe6c61d34f685edb63f849f47010d74bff4e23790c512d793",
    ("dmg", 38): "ed050b41793fe4fa6baf1d4cc57aa088b8fbc4a76f30e728451130fa591c1f94",
    ("dmg", 39): "4431d8ea817bb8741f35331fc9dbdc7390ed4d39c1ef602d8604b47cf3a317f6",
    ("dmg", 41): "dce9cfc303f8ad623cb23c8cd48dd9f38b8ff959498dc76ba191772d44ad5df8",
    ("dmg", 43): "b66df0fa1a3bfcc01f7e2c6ab366bf65202ef35d3f8070f24ae44ea081f7fcf9",
    ("dmg", 44): "248b3cf2fceaad29781ac28144460f5719e220c8327d533b02e6f1a733330236",
    ("dmg", 45): "d9811826b3961d6f8ed1c625a05f54ac63266602b146a18ffc29f8478b119819",
    ("dmg", 49): "938e033b3a4f192bfeb90663b7cebffc26f006eff2943f97b4b72ee5af5c9000",
    ("dmg", 50): "f97a545c5f8cd7db4d796a75c43f0b50a3eae0cc8af2ef570524b485bb30018a",
    ("dmg", 51): "dd58350bbd5b9bf1560ff28b8f27f3e2fae84c150384371513dc72c7a7441c4f",
    ("dmg", 53): "7e4a2459d3d7ab852b999b3d586fd3580171e753d7382a6e0ccde653e647fbf1",
    ("dmg", 58): "82d6ff15b9d7d7cca8c48a1339b1ee4974987c0bba75c91c97e40ea4949dc14a",
    ("dmg", 65): "67e03bf964c307d2b4eb3777ebac39ee3da4a2514d0212a3bcd4feeea0d4e3c1",
    ("dmg", 66): "e9d46d72c4027030d84d03f3ccea000b8b5b7ae1e3e2d84dd3eeef7352bcced6",
    ("dmg", 70): "7b80baa319d6b946b01268e35837da773c592251f9abe2dbf06afe5b8b599a80",
    ("dmg", 76): "5fb89a5bec37fae863ca21fe7295f163484130c24c73aab8e566451d1b336dac",
    ("dmg", 80): "b91672006f5960cb2060bd3cc2f34108a2dc4854bb1cfcbbb9a94c45a62b7a43",
    ("dmg", 89): "bd6717da95e1955ba68a84261d7617ce59073781f3606e49dd250a70bf81df74",
    ("dmg", 93): "a8e91b269056bdd7e1d3cf73715d344e9d07375947ab6d8055147997d9c5f1c6",
    ("dmg", 99): "dc2b69904cad639fa535c6485c619a8715b670ed2e2d7e42777ef37fb1e7c43a",
    ("dmg", 127): "5e988803f4525ab3c0af7987856b4f0e268a3cda777e9e02362df1bf20b35511",
    ("dmg", 130): "1909680eccf57cb9134de3ae1826aa185ad981d7387aa9839efe967fa77442c9",
    ("dmg", 133): "43de1754d3cd95b39e254054be4a65d94fe59f264ad6c293b13ea6c465cc7073",
    ("dmg", 135): "70bd6bc3d0dafb7cf2d4b61fd48bb0053df5646dca5a0faf9aa20bc8b8c799cf",
    ("dmg", 139): "03891f96553072f5a3162ebf0454f6589744c16166ecfa83edbf0244a0b489a8",
    ("dmg", 141): "b30edafe0c1c6fc5940599ea526ed2efb8e4a108c825e44fa32724d27e46a10f",
    ("dmg", 150): "f0fa38de06fc3c0a7ec5d6be9a8a05002278c5e6b7e9bf6e08f0a8a6111a0995",
    ("dmg", 159): "a27e6606884333d8ed8baead55f15d2ef05014eaf05cc22946053e34d3aaf1c4",
    ("dmg", 162): "c47f01a8766c71428999ecdb3cd2ff003612b11822f92c7d868903eaddb7fa99",
    ("dmg", 164): "8f0f26852c42ca4041d776f901f5cbc136b1c3cacb9513e808d40e61c3249696",
    ("dmg", 165): "d7c90c705a4f234d4fc317696b8815a52644be555cdd3c0e14f83c5fcaa19579",
    ("dmg", 166): "802a54ee7b3d10754822f13f32f218ba3777b3187d747b3dac74902d8c8a443d",
    ("dmg", 167): "bf9fea54e22fc3f39559bea0e6c5e836c565471837cf7044388cb6be57654d09",
    ("dmg", 174): "ff36ad44fca961167562cc40ef016348ed83e5cf99c3786f652e10c39e7eadfa",
    ("dmg", 182): "4de38ee76696fec5c8c1ce80d3196c3cd77045e21a8dac693e03b0d2442c83eb",
    ("dmg", 183): "6def00c52df475aed82474774282e9e8caf1b3875f74064189bbd955d211d035",
    ("dmg", 186): "4bda14b0541b8c36a782d8e4be5d2598673f5aefe060252ba1fd70838e09a95e",
    ("dmg", 199): "0b5e01447d26166e35bcbeb07ef4c51fc284629bc7f2eec4ee588fdce93099b2",
    ("dmg", 210): "581efa468373e34912561d94ff2859a01eb4b36f8d0b9bdc5d15404ecce49edd",
    ("dmg", 214): "676f8eac34205a12dfec43cc3734c9dc4084b02d2ebf1913ff9069d79e510806",
    ("dmg", 215): "122f00b04b74ff513c7e5904bad8d555cfdfbd052bd1632fce0555ee0c9cf60c",
    ("dmg", 217): "06eb80662f1d720298cd3800aba0e574ac0997e78b094d3c9e346e57ff072d65",
    ("dmg", 218): "68e20f442fb0aa734f1ee25df12350eb8597a066b871eb5f1d56fbd5b5397115",
    ("phb", 33): "772cd85c01ad2a272f6c1ae35dd6e7fbf9b5c5f070bee5eb0448655549a5683d",
    ("phb", 132): "e23b9bbea8ac6ca30293e89256a7352cb7eb288e5fa693238c7d598baccfe243",
    ("phb", 133): "79693688f61c424a29fb26d48cd1e858831b2225aba75fd254476195a8ba7002",
    ("phb", 159): "5983b805256b101d5fb7845af25b47e6af6bbc330dcedd02adb570b6b3bc0aef",
    ("phb", 185): "b29d1bb04a8ec92f52746075338757cacefce75dfec2180963aacbd3849db576",
    ("phb", 186): "08c3b7908e66858bda8497a7057958f2f839ef3f2aa758fc9c37c6bcc5891aa0",
}

TABLES = {
    "phb:r159-638": ("phb:r159-230", "服务 Services", ('服务表', '服务工钱表', 'Services Table')),
    "dmg:r15-1052": ("dmg:r15-857", "政治形式 Forms of Government", ('政治形式表', 'Forms of Government Table')),
    "dmg:r45-1295": ("dmg:r45-363", "外层位面 Outer Planes", ('外层位面表', 'Outer Planes Table')),
    "dmg:r99-187": ("dmg:r99-0", "受训升级 Training to Gain Levels", ('受训升级表', 'Training to Gain Levels Table')),
    "dmg:r210-438": ("dmg:r210-0", "非玩家角色特性 NPC Features", ('非玩家角色特性', '非玩家角色特性表', 'NPC特性', 'NPC特性表', 'NPC Features')),
    "dmg:r217-612": ("dmg:r217-386", "起始区域 Starting Area", ('起始区域表', 'Starting Area Table')),
}

CUTS = {
    "phb:r33-0": ('phb:r33-161',),
    "phb:r132-805": ('phb:r133-0',),
    "phb:r159-230": ('phb:r159-877',),
    "phb:r185-1443": ('phb:r185-1755',),
    "dmg:r10-0": ('dmg:r10-465',),
    "dmg:r13-1096": ('dmg:r13-1287',),
    "dmg:r15-857": ('dmg:r15-1764', 'dmg:r16-415'),
    "dmg:r19-224": ('dmg:r19-619',),
    "dmg:r19-1880": ('dmg:r19-1919', 'dmg:r19-1933', 'dmg:r19-1960', 'dmg:r19-1981', 'dmg:r19-2002'),
    "dmg:r21-1182": ('dmg:r21-1533',),
    "dmg:r28-1805": ('dmg:r28-1864',),
    "dmg:r29-956": ('dmg:r29-1095',),
    "dmg:r35-0": ('dmg:r35-110',),
    "dmg:r36-348": ('dmg:r36-533',),
    "dmg:r36-954": ('dmg:r36-1777',),
    "dmg:r38-1545": ('dmg:r38-1617',),
    "dmg:r39-1013": ('dmg:r39-1136',),
    "dmg:r41-676": ('dmg:r41-789',),
    "dmg:r43-0": ('dmg:r43-1043',),
    "dmg:r44-0": ('dmg:r44-202',),
    "dmg:r44-1341": ('dmg:r44-2021',),
    "dmg:r45-363": ('dmg:r45-1754',),
    "dmg:r49-2052": ('dmg:r49-2086', 'dmg:r49-2150', 'dmg:r49-2161', 'dmg:r49-2183'),
    "dmg:r50-890": ('dmg:r50-1263',),
    "dmg:r53-444": ('dmg:r53-777',),
    "dmg:r58-970": ('dmg:r58-1027',),
    "dmg:r65-703": ('dmg:r65-1318',),
    "dmg:r66-0": ('dmg:r66-295',),
    "dmg:r70-1267": ('dmg:r70-1345',),
    "dmg:r76-620": ('dmg:r76-717',),
    "dmg:r80-1924": ('dmg:r80-2004',),
    "dmg:r89-1629": ('dmg:r89-1829', 'dmg:r89-1912'),
    "dmg:r93-0": ('dmg:r93-551',),
    "dmg:r99-0": ('dmg:r99-130',),
    "dmg:r127-624": ('dmg:r127-663', 'dmg:r127-676', 'dmg:r127-756', 'dmg:r127-767', 'dmg:r127-790', 'dmg:r127-821', 'dmg:r127-835'),
    "dmg:r130-2122": ('dmg:r130-2165', 'dmg:r130-2239', 'dmg:r130-2260'),
    "dmg:r133-1427": ('dmg:r133-1894', 'dmg:r133-1984', 'dmg:r133-2086', 'dmg:r133-2154', 'dmg:r133-2261', 'dmg:r133-2440'),
    "dmg:r135-0": ('dmg:r135-95',),
    "dmg:r139-1173": ('dmg:r139-1237',),
    "dmg:r141-489": ('dmg:r141-550',),
    "dmg:r150-0": ('dmg:r150-811',),
    "dmg:r159-0": ('dmg:r159-587',),
    "dmg:r162-487": ('dmg:r162-741',),
    "dmg:r164-650": ('dmg:r164-1058',),
    "dmg:r166-953": ('dmg:r167-208',),
    "dmg:r174-320": ('dmg:r174-365',),
    "dmg:r182-1946": ('dmg:r182-2019',),
    "dmg:r186-1340": ('dmg:r186-1565',),
    "dmg:r199-306": ('dmg:r199-412',),
    "dmg:r210-0": ('dmg:r210-471',),
    "dmg:r214-763": ('dmg:r214-843',),
    "dmg:r215-198": ('dmg:r215-598',),
    "dmg:r217-386": ('dmg:r217-408',),
    "dmg:r218-369": ('dmg:r218-401',),
}
