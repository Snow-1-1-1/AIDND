from engine.feature_catalog import monk_level
from engine import checks


def ki_summary(card):
    pool=card.get("resources",{}).get("气")
    if monk_level(card)>=2 and pool is not None:
        return {"remaining":pool["remaining"],"max":pool["max"],
                "dc":8+checks.proficiency(card)+checks.mod(card,"wis"),
                "recovery":"短休或长休期间冥想至少30分钟，恢复全部气。","source":"phb:r78-541"}
