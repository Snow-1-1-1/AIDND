import re


OBSERVE = re.compile(r"观察|看清|看见|看到|辨认|辨出|留意|察看|仔细看|听清|听见|听到|辨听|倾听|细听|侧耳|察觉|搜寻|搜查|查看|检查|勘察|认出|窥|发现|侦察|察探")

OBS_SKILLS = {"调查","察觉","洞悉","求生","自然","历史","奥秘","宗教"}

def player_messages(rows):
    return [{k:v for k,v in m.items() if k not in {"private_observation","individual_accounts"}} for m in rows]
