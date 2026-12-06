"""Share one world clock between explicitly simultaneous training sessions."""
from engine import initiative
import re

from engine import rules_downtime


OVERLAP = re.compile(r"同时|同一(?:时段|时间|堂课)|一同|一起|一道|同步|共同上课")
SEQUENTIAL = re.compile(r"轮流|先后|依次|分开上课|先.{1,40}(?:然后|随后|接着|再由|再让|再轮到)")


def training_session(state, ops, request):
    lessons = [op for op in ops if op.get("op") == "downtime" and op.get("mode") == "train"]
    if not lessons or not request:
        return None
    actors = [op.get("actor", "hero") for op in lessons]
    if any(not isinstance(k, str) for k in actors):
        raise ValueError("请选择实际参加课程的角色。")
    overlap = OVERLAP.search(request)
    sequential = SEQUENTIAL.search(request)
    party = state.get("party", {})
    hero = party.get("hero", {}).get("name", "")
    companion = party.get("companion", {}).get("name", "")
    mentions_companion = "同伴" in request or "队友" in request or bool(companion and companion in request)
    mentions_hero = "我" in request or "主角" in request or bool(hero and hero in request)
    both = bool(re.search(r"我们(?:俩|两个|两人)?|两名学员|两人(?:都|均|各自)", request) or
                (mentions_hero and mentions_companion))
    if len(set(actors)) < 2:
        one = re.search(r"只(?:有|让|教|由|给)?(?:我|主角|同伴|队友)|旁听|陪同", request)
        if both and overlap and not one and not sequential and "companion" in party:
            raise ValueError("两名学员都已要求同时受训，请分别列出各自的 train 操作和合资格的导师。")
        return None
    if sequential and not overlap:
        return None
    if not (both and overlap) or sequential:
        raise ValueError("请先确认两名学员同时上课还是依次上课，再按各自的安排登记。")
    if (len(lessons) != len(ops) or len(actors) != len(set(actors)) or
            any(op.get("when") or op.get("helpers") for op in lessons)):
        raise ValueError("同时训练请为每名学员分别列一项课程，其他动作或分段进修需要另行排程。")
    schedule = [(op.get("days", 1), op.get("hours", 8), op.get("minutes")) for op in lessons]
    if any(slot != schedule[0] for slot in schedule[1:]):
        raise ValueError("两门课的每日工时或总天数不同，请先确定共同上课的时段。")
    if re.search(r"不(?:要|是|能)?(?:同时|一起|一同)|(?:只|仅)(?:我|主角|同伴|队友)", request):
        raise ValueError("请依实际获准上课的学员排程。")
    return TrainingSession(len(lessons), rules_downtime.nutrition_cutoff(state))


class TrainingSession:
    def __init__(self, count, deadline):
        self.remaining = count
        self.intervals = None
        self.deadline = deadline

    def settle(self, state, op, out, sources, context, request):
        start = state["minutes"]
        intervals = []

        def advance_calendar(work, minutes):
            # The single-student rule uses this clock for its day boundaries.
            # World effects tick only after the shared schedule is confirmed.
            end = round(work["minutes"] + minutes, 2)
            if self.deadline is not None and end > self.deadline:
                raise ValueError("下一次饮食结算后需要重新确认两名学员的状况和课时。")
            intervals.append(minutes)
            work["minutes"] = end

        receipt = []
        rules_downtime.apply(state, op, receipt, sources, context, request, advance_clock=advance_calendar)
        # All students reach the same interruption. Show both personal receipts
        # and the common pause once, after the shared time has actually elapsed.
        interrupted = rules_downtime.NUTRITION_PAUSE in receipt
        out.extend(line for line in receipt if line != rules_downtime.NUTRITION_PAUSE)
        state["minutes"] = start
        if self.intervals is not None and self.intervals != intervals:
            raise ValueError("两名学员的已有日历或结课日期不同，请先选双方均可参加的时段。")
        self.intervals = intervals
        self.remaining -= 1
        if not self.remaining:
            living = [card for card in state["party"].values() if interrupted and card["status"] == "alive"]
            for minutes in intervals:
                initiative.clock(state, minutes)
            if interrupted:
                for card in living:
                    if card["status"] == "dead":
                        out.append(f"{card['name']}已死亡，课程在此中止。")
                out.append(rules_downtime.NUTRITION_PAUSE)
