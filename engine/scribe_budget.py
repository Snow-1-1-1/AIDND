import re


NUMBER=r"(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百千]+)"


TIME_CAP=re.compile(r"(?:最多|至多|只花|只用|只有|不超过|时间上限(?:为|是)?)(?:花|用)?\s*"
                    rf"(?P<count>{NUMBER}|半)\s*个?(?P<half>半)?\s*(?:"
                    rf"(?P<hours>小时|钟头)(?:半|(?:零|又)?(?P<extra>{NUMBER})分钟)?|分钟)")


def respect_budget(request,fee,minutes):
    if not request:return
    from engine import trade as library_trade
    from engine import rules_downtime
    cap=rules_downtime._budget(request)
    if cap is not None and fee*100>cap:raise ValueError(f"这次抄录需要 {fee} 金币，超出你给的预算。")
    def quantity(value):
        if value=="半":return 0.5
        return float(value) if "." in value else library_trade._number(value)
    for span in TIME_CAP.finditer(request):
        amount=quantity(span["count"])+(0.5 if span["half"] else 0)
        if span["hours"]:
            amount=amount*60
            if span["extra"]:amount+=quantity(span["extra"])
            elif span[0].endswith("半"):amount+=30
        if minutes>amount:
            raise ValueError(f"这次完整抄录需要 {minutes} 分钟，超出你给的时间。")
