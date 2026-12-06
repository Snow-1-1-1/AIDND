"""Printed currency denominations and prices."""
import re
from fractions import Fraction


COINS = {"铜币":1,"银币":10,"银金币":50,"金币":100,"铂金币":1000}


def _number(token):
    if token.isdecimal():
        return int(token)
    digits = "零一二三四五六七八九"
    total = pending = 0
    for ch in token.replace("两","二"):
        if ch in digits:
            pending = digits.index(ch)
        elif ch in "十百千":
            total += (pending or 1)*{"十":10,"百":100,"千":1000}[ch]
            pending = 0
    return total+pending


def _prices(line):
    number=r"(?:[零一二两三四五六七八九十百千]+|\d+(?:\.\d+)?)"
    coin=r"\s*(?:枚|个)?\s*(?:铂金|银金|金|银|铜)(?:币|块)?"
    vague=rf"(?:大约|大概|约莫|约)\s*{number}{coin}|(?:{number}(?:{coin})?\s*(?:到|至|[-~～])\s*{number}|[一二两三四五六七八九]{{2}}|[十百千]?几){coin}|{number}{coin}\s*左右"
    values=[]
    for clause in re.split(r"[，,。；;！？!?\n]",line):
        if not re.search(vague,clause):
            values.extend(_exact_prices(clause))
    return values


def _exact_prices(line):
    end = None
    values = []
    for m in re.finditer(r"([零一二两三四五六七八九十百千]+|\d+(?:\.\d+)?)\s*(?:枚|个)?\s*(铂金|银金|金|银|铜)(?:币|块)?", line):
        count = Fraction(m[1]) if "." in m[1] else _number(m[1])
        amount = count*COINS[m[2]+"币"]
        if end is not None and line[end:m.start()].strip() in {"","和","加","加上","另加"}:
            values[-1] += amount
        else:
            values.append(amount)
        end = m.end()
    return [int(value) for value in values if int(value)==value]


def balance(inventory):
    return sum(inventory.get(c,0)*value for c,value in COINS.items())
