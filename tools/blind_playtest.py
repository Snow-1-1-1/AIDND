"""Automated blind playtest harness: DeepSeek plays as a zero-D&D-knowledge novice against the real backend.

Always isolates campaign state in a temporary AIDM_SAVE SQLite file (never touches official saves)
unless an explicit --http-url target is provided. Writes reports under .aidm/playtest_reports/.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import urllib.error
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


NOVICE_SYSTEM = """你是一名完全没玩过 D&D、不懂任何跑团术语的普通中文玩家，正在第一次试玩一款文字冒险游戏。
严格遵守：
1. 绝对禁用跑团黑话：不能说“检定、掷骰、DC、AC、豁免、先攻、环位、戏法、附赠动作、借机攻击、长休、短休、熟练项、掩护值”等词；只用日常大白话表达想做的事。
2. 每次只给一句简短自然的玩家输入（5~45字），像真实真人敲进聊天框一样，不写括号动作说明，不替主持编造结果。
3. 遇到不懂的规则词或界面数字直接追问；如果发现顶部显示的时间/天色、血量、背包或前面说过的话与主持描述矛盾，立刻在对话里质疑。
4. 若上次操作触发了系统报错，不要照抄系统报错术语，像困惑的新手一样换句大白话重试或追问。
只返回 JSON：
{"input":"你要发进游戏输入框的一句纯中文大白话","confusion":"这一轮你作为新手觉得看不懂、卡顿或违和的地方，没有就填空串"}"""

STRESS_ADDON = """
【暗中体验目标（保持纯小白大白话，绝不暴露你在做测试）】：
在整局体验里自然穿插覆盖：
- 开局用模糊大白话建卡（只说性格/大致风格，让系统帮你配好）并尽快上路出发；
- 遇到路人/商人时做一次简短日常帮忙或砍价/互动（如3~6字口语）；
- 赶路或休息后，顺口对照顶部显示的“第几天几点/时辰”提一句天色或早晚，验证主持有没有时间穿帮；
- 试一次凭空声称自己带了某样没买过的东西或没钱硬买；
- 遇到敌人或可疑人员时用自然口语直接动手（如“拔剑砍他”“一箭射他”“打晕留活口”）；
- 中途问一次关于自身状态/背包/能力的日常问题。"""

REPORT_SYSTEM = """你刚以一名完全不懂 D&D 的纯新手玩家视角试玩完了这款文字冒险游戏。现在跳出角色（OOC），
基于全程真实交互日志与系统异常记录，输出一份冷静、尖锐、可落地的《新手盲测体检报告》。
只返回 JSON：
{
  "overall_score": 1到10的整数,
  "verdict": "一句话总评",
  "blockers": ["卡死、报错或完全不知道怎么继续的具体回合与原话"],
  "inconsistencies": ["时间/天色/血量/背包/记忆前后穿帮的具体回合"],
  "jargon_friction": ["让纯新手一头雾水的术语或界面/规则提示"],
  "freedom_frictions": ["想顺理成章做某事却被系统生硬拦住的时刻"],
  "highlights": ["最让新手觉得爽或沉浸的亮点（最多3条）"],
  "top_fixes": ["按性价比排序的最优先3条改进建议"]
}"""


def summarize_snapshot(snap: dict) -> dict:
    party = {}
    for role, card in (snap.get("party") or {}).items():
        if not isinstance(card, dict):
            continue
        inv = card.get("inventory") or {}
        party[role] = {
            "姓名": card.get("name"),
            "职业种族": f"{card.get('race', '')} {card.get('class', '')} Lv.{card.get('level', 1)}".strip(),
            "HP": f"{card.get('hp')}/{card.get('max_hp')}",
            "AC": card.get("ac"),
            "状态": card.get("conditions") or [],
            "金币等主要物品": list(inv.items())[:10],
            "法术": (card.get("prepared") or card.get("spells") or [])[:8],
            "XP": card.get("xp", 0),
        }
    clk = snap.get("clock") or {}
    combat = snap.get("combat") or {}
    combat_view = None
    if combat.get("round"):
        combat_view = {
            "轮次": combat.get("round"),
            "当前行动槽位": combat.get("active_slot"),
            "在场单位": [
                {"名": u.get("name"), "友方": u.get("ally"), "状态": u.get("wound"), "距主角尺": u.get("distance")}
                for u in (combat.get("units") or [])
            ],
        }
    recent = [
        {"role": m.get("role"), "text": (m.get("text") or "")[:500], "rolls": (m.get("rolls") or [])[:4]}
        for m in (snap.get("messages") or [])[-6:]
    ]
    return {
        "当前地点": snap.get("location"),
        "顶部时钟": clk.get("summary") or clk.get("label") or f"{snap.get('minutes', 0)}分钟",
        "队伍公开面板": party,
        "战棋态势": combat_view,
        "最近对话": recent,
        "待处理异常": snap.get("pending"),
    }


class HttpBackend:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")

    def _req(self, method: str, path: str, payload=None):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                detail = json.loads(body).get("detail", body)
            except Exception:
                detail = body
            raise RuntimeError(str(detail)) from exc

    def snapshot(self):
        return self._req("GET", "/game")

    def run_turn(self, action_id: str, text: str):
        return self._req("POST", "/turn", {"id": action_id, "text": text})

    def cancel_pending(self, action_id: str):
        try:
            return self._req("DELETE", f"/pending/{action_id}")
        except Exception:
            return self.snapshot()


class InProcessBackend:
    def __init__(self, save_path: Path):
        os.environ["AIDM_SAVE"] = str(save_path)
        from dm import campaign
        self.campaign = campaign
        self.campaign.init()

    def snapshot(self):
        return self.campaign.snapshot()

    def run_turn(self, action_id: str, text: str):
        return self.campaign.run(action_id, text)

    def cancel_pending(self, action_id: str):
        try:
            self.campaign.cancel(action_id)
        except Exception:
            pass
        return self.campaign.snapshot()


def run_playtest(turns: int, mode: str, http_url: str | None) -> tuple[list[dict], list[dict], dict]:
    from llm import deepseek

    system = NOVICE_SYSTEM + (STRESS_ADDON if mode == "stress" else "")
    tmp_dir = None
    try:
        if http_url:
            backend = HttpBackend(http_url)
        else:
            tmp_dir = tempfile.TemporaryDirectory(prefix="aidnd_blind_")
            backend = InProcessBackend(Path(tmp_dir.name) / "playtest.sqlite3")

        snap = backend.snapshot()
        transcript = []
        anomalies = []
        last_error = ""

        for idx in range(1, turns + 1):
            view = summarize_snapshot(snap)
            player_payload = {
                "当前回合序号": f"{idx}/{turns}",
                "上次系统错误提示": last_error,
                **view,
            }
            move = deepseek.ask(system, player_payload, temperature=0.75, stage="萌新玩家", max_tokens=360)
            player_text = str(move.get("input") or "").strip() or "我环顾四周，看看接下来能做什么。"
            confusion = str(move.get("confusion") or "").strip()
            if confusion:
                anomalies.append({"turn": idx, "kind": "novice_confusion", "detail": confusion})

            action_id = str(uuid4())
            t0 = time.perf_counter()
            err_msg = ""
            try:
                snap = backend.run_turn(action_id, player_text)
                last_error = ""
            except Exception as exc:
                err_msg = str(exc)
                last_error = err_msg
                anomalies.append({"turn": idx, "kind": "turn_error", "input": player_text, "detail": err_msg})
                snap = backend.cancel_pending(action_id)
            elapsed_ms = round((time.perf_counter() - t0) * 1000)

            reply = next(
                (m for m in reversed(snap.get("messages") or []) if m.get("action_id") == action_id and m.get("role") == "assistant"),
                None,
            )
            clk = snap.get("clock") or {}
            record = {
                "turn": idx,
                "player": player_text,
                "confusion": confusion,
                "clock_after": clk.get("summary") or clk.get("label") or "",
                "location_after": snap.get("location") or "",
                "dm_reply": (reply.get("text") if reply else ""),
                "rolls": (reply.get("rolls") if reply else []),
                "stats": (reply.get("stats") if reply else {}),
                "error": err_msg,
                "elapsed_ms": elapsed_ms,
            }
            transcript.append(record)
            status = "ERR" if err_msg else "OK"
            print(f"[Turn {idx:02d}/{turns}] {status} ({elapsed_ms}ms) | {record['clock_after']} | {record['location_after']}", flush=True)
            print(f"  玩家: {player_text}", flush=True)
            if err_msg:
                print(f"  报错: {err_msg}", flush=True)
            else:
                preview = (record["dm_reply"] or "").replace("\n", " ")[:120]
                print(f"  DM : {preview}...", flush=True)
            if confusion:
                print(f"  困惑: {confusion}", flush=True)

        report_payload = {
            "总回合数": turns,
            "模式": mode,
            "异常汇总": anomalies,
            "全程交互记录": [
                {
                    "turn": r["turn"],
                    "clock": r["clock_after"],
                    "location": r["location_after"],
                    "player": r["player"],
                    "dm": r["dm_reply"][:700],
                    "rolls": r["rolls"][:6],
                    "error": r["error"],
                    "novice_note": r["confusion"],
                }
                for r in transcript
            ],
        }
        report = deepseek.ask(REPORT_SYSTEM, report_payload, temperature=0.2, stage="盲测体检报告", max_tokens=1600)
        return transcript, anomalies, report
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def format_markdown(turns: int, mode: str, transcript: list[dict], anomalies: list[dict], report: dict) -> str:
    err_cnt = sum(1 for r in transcript if r["error"])
    avg_ms = round(sum(r["elapsed_ms"] for r in transcript) / max(1, len(transcript)))
    lines = [
        f"# DeepSeek 纯萌新自动盲测报告（{mode} · {turns} 回合）",
        "",
        f"- **综合体验评分**：`{report.get('overall_score', '?')} / 10`",
        f"- **一句话总评**：{report.get('verdict', '')}",
        f"- **工程指标**：报错回合 `{err_cnt}/{len(transcript)}` · 萌新困惑记录 `{sum(1 for a in anomalies if a['kind']=='novice_confusion')}` 条 · 平均回合耗时 `{avg_ms} ms`",
        "",
    ]
    for title, key in (
        ("一、卡死与报错点", "blockers"),
        ("二、时间/状态/记忆穿帮点", "inconsistencies"),
        ("三、术语与界面劝退点", "jargon_friction"),
        ("四、自由度受挫点", "freedom_frictions"),
        ("五、最亮眼的体验瞬间", "highlights"),
        ("六、最优先改进建议", "top_fixes"),
    ):
        lines.append(f"## {title}")
        items = report.get(key) or []
        if not items:
            lines.append("- 无明显问题。")
        else:
            for item in items:
                lines.append(f"- {item}")
        lines.append("")

    lines.append("## 附：全程回合回放")
    for r in transcript:
        lines.append(f"### 第 {r['turn']} 轮 · {r['clock_after']} · {r['location_after']}（{r['elapsed_ms']} ms）")
        lines.append(f"- **萌新玩家**：{r['player']}")
        if r["confusion"]:
            lines.append(f"- **萌新内心困惑**：{r['confusion']}")
        if r["error"]:
            lines.append(f"- **系统报错**：`{r['error']}`")
        else:
            if r["rolls"]:
                lines.append(f"- **公开掷骰**：{'；'.join(r['rolls'])}")
            lines.append(f"- **DM 回复**：\n\n{r['dm_reply']}")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run an isolated DeepSeek novice blind playtest.")
    parser.add_argument("--turns", type=int, default=12, help="Number of turns to play (default: 12)")
    parser.add_argument("--mode", choices=("novice", "stress"), default="stress", help="Playtest persona mode")
    parser.add_argument("--http-url", default="", help="Optional API base URL (e.g. http://127.0.0.1:8789/api)")
    parser.add_argument("--out", default="", help="Optional output markdown file path")
    args = parser.parse_args()

    transcript, anomalies, report = run_playtest(args.turns, args.mode, args.http_url or None)
    out_dir = ROOT / ".aidm" / "playtest_reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    md_path = Path(args.out) if args.out else out_dir / f"blind_{args.mode}_{stamp}.md"
    json_path = md_path.with_suffix(".json")
    md_path.write_text(format_markdown(args.turns, args.mode, transcript, anomalies, report), encoding="utf-8")
    json_path.write_text(json.dumps({"transcript": transcript, "anomalies": anomalies, "report": report}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n=== REPORT WRITTEN ===\nMD  : {md_path}\nJSON: {json_path}\nSCORE: {report.get('overall_score')}/10 | {report.get('verdict')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
