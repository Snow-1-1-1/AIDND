"""Single source of truth for in-world calendar day, 24h clock, and daylight phase.

Day 1 starts at 06:00 dawn (minutes=0 -> Day 1 06:00). Day increments at 00:00
midnight so the clock never jumps backward from Day 1 23:59 to Day 1 00:00.
"""
from __future__ import annotations

import math

DAWN_OFFSET = 360  # 06:00 = 360 minutes past midnight
PERIODS = (
    (5, "深夜", "夜幕深沉"),
    (6, "拂晓", "天色将明"),
    (9, "清晨", "晨光初起"),
    (12, "上午", "日头渐高"),
    (14, "正午", "日中天"),
    (18, "午后", "午后日斜"),
    (20, "傍晚", "暮色渐沉"),
    (24, "夜间", "夜色已深"),
)


def phase_for_hour(hour_float: float) -> str:
    if 5 <= hour_float < 8:
        return "dawn"
    if 8 <= hour_float < 17:
        return "day"
    if 17 <= hour_float < 20:
        return "dusk"
    return "night"


def describe(minutes: float | int | None) -> dict:
    total = max(0.0, float(minutes or 0))
    clock_total = math.floor(total) + DAWN_OFFSET
    day = clock_total // 1440 + 1
    clock_mins = clock_total % 1440
    hour, minute = divmod(clock_mins, 60)
    hour_float = clock_mins / 60.0
    period, daylight = next((p, d) for limit, p, d in PERIODS if hour_float < limit)
    is_night = not (6 <= hour < 18)
    glyph = "☾" if is_night else "☀"
    hh = f"{hour:02d}"
    mm = f"{minute:02d}"
    return {
        "day": day,
        "hour": hour,
        "minute": minute,
        "hh": hh,
        "mm": mm,
        "hhmm": f"{hh}:{mm}",
        "period": period,
        "daylight": daylight,
        "phase": phase_for_hour(hour_float),
        "is_night": is_night,
        "glyph": glyph,
        "label": f"{glyph} 第 {day} 天 {hh}:{mm} {period}",
        "summary": f"第 {day} 天 {hh}:{mm}（{period}，{daylight}）",
    }


def summary(minutes: float | int | None) -> str:
    return describe(minutes)["summary"]
