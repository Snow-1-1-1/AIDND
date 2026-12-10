# AIDND 架构铁律（严禁违背）

本项目（旅人手记 · 中文 AI 地下城主）采用 **「确定性规则引擎管状态与硬不变量 + LLM 管自然语言语义」** 架构，严格遵守 [MODULES.md](MODULES.md) 的九层向下依赖边界（`books → llm → engine → adventures → storage → view → builder → dm → app`）。

## 五条红线（永远不准犯）

1. **严禁堆叠中文短语正则给缺失的状态机打补丁**
   - 不要为了接住玩家的某种口语（如「我继续」「好」「拿走」「明天中午前回来」「押给他」）而往 `dm/narration.py`、`dm/turns.py` 或 `engine/` 里加中文长正则、短语白名单、否定排除词表或靠正则反扫上一轮聊天记录。
   - **正确做法**：
     - 跨回合待完成事件（报价、借贷、待交接钱物、抵押托管、待确认选择等）必须建模为 **`state` 里的显式状态对象**（参照 `state["market_offers"]`、`state["pending_transfers"]`、`state["escrow"]`、`state["travel"]["known_corridors"]`），路由与复核只看显式状态，不猜聊天文本。
     - 自然语言语义分流（如 `mode`、`protocol_intents`、`time_skip`）统一放在 `dm/retrieval.py` 的 `lookup_hints` 结构化 JSON 字段里由模型判断，绝不下沉成中文排除正则。

2. **账目与叙事必须「硬绑定」，禁止「软对齐」**
   - 任何物品/钱币的增减、抵押、赎回、交易只能通过确定性引擎操作（`trade`、`item`、`custody`、`pickup` 等）改变 `state`。
   - 尚未结算的待交接实物必须留在 `state["pending_transfers"]`，已押出的物品必须从 `inventory` 扣除并记入 `state["escrow"]`；规划器、叙事器与复核器共享同一份显式状态，不得靠正则扫正文猜有没有写假账。

3. **保持 `dm/turns.py` 主循环纯净**
   - 严禁继续往 `turns._run()` 主循环里堆 `if stage == "new" and "..." in text:` 类硬编码子串特判。
   - 确定性的角色卡/前端按钮协议命令统一收拢在 `dm/protocol_commands.py` 或 `dm/local_handlers.py`；自由对话一律走标准状态机（`new → retrieved → initiative → rolled → resolved → done`）。

4. **区分规则引擎不变量与后台元信息**
   - 引擎规则校验（背包不足、未准备法术、距离超限、先攻次序等）必须严格守卫；
   - 后台 DM 元信息（`npc_updates[].interest`、`memories` 旁白摘录、`storyline.id`、格式错误的 `offers`/`transfers`）在前两次重试严格纠偏，末次重试（`last_attempt=True`）允许剔除残缺元信息并保留有效正文，不得把有效回合炸成 502。

5. **每次改动必须通过架构、协议与真模型闭环验证**
   - 任何引擎 op 新增或修改都必须同步更新 `engine/protocols.py` 与 `tests/test_protocol_completeness.py`，并通过 `tests.test_architecture`（九层 DAG 无环）与 `tools/qa_gate.py`。
   - 禁止修改 `main`/`test` 分支、禁止触碰正式存档（`.aidm`）与 `.blindtest/` 目录；所有真模型回归测试必须在 `tempfile.TemporaryDirectory()` 临时副本上隔离运行。
