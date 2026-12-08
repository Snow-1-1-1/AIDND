# 旅人手记 · Edition B「典藏羊皮手抄本」UI 与制图设计规范

本规范吸收了 [anthropics/skills · frontend-design](https://github.com/anthropics/skills/blob/main/skills/frontend-design/SKILL.md) 的设计前置与 Token 纪律，以及 [heydamir/unslop](https://github.com/heydamir/unslop) / [felipebasurto/unslop-ui](https://github.com/felipebasurto/unslop-ui) 的反 AI 套路红线，并针对 **中文 D&D 5e 跑团 CRPG + 2D 铜版水彩战棋桌** 进行垂直定制。

---

## 一、核心美学定调（Design Direction）

- **唯一视觉隐喻**：摊开的 18 世纪博物学探险手抄本与铜版手工上色舆图（Illuminated Cartographer's Folio）。
- **记忆点（Signature Elements）**：
  1. 贴合双铜版横线的**书口皮革索引签**（`.folio-tabs`）与低噪**书眉卷宗栏**（`.folio-colophon`）。
  2. 左页**去框化中文衬线战记**（DM 叙事无气泡无阴影，玩家行动为墨松绿边注块，检定为圆形封蜡单骰徽章）。
  3. 右页**镌刻角色账簿条 + 铜版水彩战棋图版**（真实场景实体按尺幅等比落图，无虚假装饰物）。
  4. 所有二级弹窗（战役大厅、角色卡、行囊、法术书、舆图、规则原文、桌面骰盘）与主书页共享同一套羊皮纸、墨松绿、朱砂封蜡与古黄铜语言。

---

## 二、70 / 20 / 10 色板与字体 Token

| 比例 | 角色 | Token / 色值 | 使用规范 |
| :--- | :--- | :--- | :--- |
| **70%** | 羊皮纸与书页基底 | `--folio-paper: #f6f0e2`<br>`--folio-page-right: #f8f3e6`<br>`--folio-linen: #efe7d4`<br>`--folio-card: #fcf8ee` | 主画布、弹窗纸面、书眉与内嵌条目底色 |
| **20%** | 墨迹与铜版细线 | `--folio-ink: #1e2822`<br>`--folio-ink-muted: #675f4e`<br>`--folio-rule: #cfc1a0` | 正文排版、页眉分隔线、表格与虚线脚注 |
| **10%** | 印章与强调色 | `--folio-ink-forest: #193529`<br>`--folio-crimson: #8f3428`<br>`--folio-brass: #b58d46` | 墨松绿（主操作/当前书签/掩体）、朱砂红（战斗/敌方/破坏）、古黄铜（线框/暴击/光晕） |

### 排印分工
- **衬线体（`--serif`）**：战役标题、章节标题、DM 长叙事正文（`15px / 1.88` 行高）、实体与角色名、骰面大数字。
- **无衬线体（`--sans`）**：书眉元信息、控件标签、紧凑数值栏；所有数值（HP、AC、距离、法术位、金额、骰点）强制启用 `font-variant-numeric: tabular-nums`。

---

## 三、去 AI 味红线（Unslop Guardrails）

1. **禁止套娃圆角 SaaS 卡片**：圆角统一收束在 `2px–3px`（仅圆形骰徽/令牌/法术珠保持圆形）；以 `1px` 铜版细线与 `2.5px–3px` 左侧色条区分层级，禁用弥散大阴影与卡片悬浮弹跳（`translateY`）。
2. **禁止原生系统 Emoji 充当 UI 图标**：控件、分组标题、骰盘页眉不使用 `🔊 / 🏷 / 🎲 / 🎒 / ⛶` 等彩色 Emoji，改用克制的中文排版词或单色矢量描边图标。
3. **禁止冗余按钮箭头与假装饰**：主提交按钮不追加无意义 `→` 箭头；不加装饰编号（`01 //`）、不加无意义的解释性副标题与呼吸灯假状态。
4. **禁止主动式推荐选项条**：不复原 `#command-dock` 或快捷指令推荐芯片，保持自由落笔与地图点击交互的纯粹感。
5. **硬性可读性与无障碍基线**：浅色羊皮页眉（`#efe7d4`）内所有按钮与标题必须使用深墨松绿（`#193529`，对比度 ≥ 7:1），表单原生控件显式声明 `color-scheme: light`，并尊重 `prefers-reduced-motion`。

---

## 四、2D 战棋铜版水彩制图铁律

1. **100% 世界坐标锚定**：[battle_terrain.js](file:///D:/AIDND/static/battle_terrain.js) 中所有地表水彩晕染、等高线、木板接缝、石砖裂纹、道路车辙、浪线均严格绑定世界英尺坐标（`project([wx, wy])` + `tileRand` 空间哈希），平移缩放严禁出现任何贴屏残留。
2. **地图即真相**：不绘制无实体对应的角落假树/碎石；地图上所有地物均由 [battle_props.js](file:///D:/AIDND/static/battle_props.js) 按真实 `size: [长, 宽]` 绘制在 `propLayer`（低于单位棋子层）。
3. **统一西北光源**：全部地物与棋子统一左上（西北）受光、右下（东南）投影（`rgba(28, 24, 16, .22)`），保持全图立体统一感。
4. **模块化分层，禁止屎山**：
   - `static/folio.css`：主书页双页布局、书眉与战棋台容器。
   - `static/folio_modals.css`：全部二级弹窗（战役大厅、角色卡/建卡、行囊、法术书、舆图、原文、骰盘）的手抄本统一精修。
   - `static/battle_terrain.js`：10 类地貌识别与铜版水彩地表绘板。
   - `static/battle_props.js`：声明式真实地物手绘注册表。
   - `static/tactical.js`：相机、交互选点、无碰撞羊皮铭牌与制图罗盘/比例尺。
