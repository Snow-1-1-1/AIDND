from books import supplements


FEATS = "警觉 运动员 演员 冲锋手 强弩专家 防御式决斗 双持客 地城探索者 耐性 元素导师 擒抱者 巨武器大师 医疗师 重甲运用 重甲大师 领袖之证 敏锐心灵 轻甲运用 语言学家 幸运 巫师杀手 魔法学徒 战技专家 中甲大师 灵活移动 中甲运用 骑乘战斗 观察力 长柄武器大师 强健身心 仪式施法者 凶蛮打手 哨兵 神射手 盾牌大师 熟习 隐伏者 法术射手 斗殴高手 健壮 战地施法者 武器大师".split()

PHB_FEATS=tuple(FEATS)

FEATS+=list(supplements.FEATS)
