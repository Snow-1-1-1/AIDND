from engine import rules_conditions


def present(card, place):
    if not card or card.get("status")!="alive" or rules_conditions.all_names(card)&{"石化","昏迷"}:
        return False
    loc=card.get("travel_location")
    return loc==place if loc else not card.get("travel_separated")


def accounts(recent,card,key):
    return [m for m in recent if m.get("role")=="assistant" and m.get("witness_version")==1
            and (m.get("witnessed_for",{}).get(key)==card.get("id") or m.get("individual_accounts",{}).get(key,{}).get("id")==card.get("id"))]


def account_text(message,role):
    return message.get("individual_accounts",{}).get(role,{}).get("text") or message.get("private_observation") or message["text"]
