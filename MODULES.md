# 模块边界

生产代码从调用方导入下表列出的依赖。两个基础包独立。函数内导入也受同一边界约束。

| 模块 | 职责与常用入口 | 可直接依赖的项目包 |
| --- | --- | --- |
| `books/` | 本地典籍与证据。用 `library` 检索、`handbook` 定位引文、`adventure_registry` 发现战役，`adventure_maps` 登记玩家地图。 | 无 |
| `llm/` | `deepseek.ask` 负责 HTTP、JSON、重试与用量。 | 无 |
| `engine/` | `transactions.apply` 执行确定性规则，`protocols.assemble` 公开当前可用操作。 | books |
| `adventures/` | `hooks.for_campaign` 选择战役钩子。具体遭遇与旅程由各战役子包实现。 | books、engine |
| `storage/` | `persistence` 管理 SQLite 事务和回合断点，`world` 和 `door_history` 管理初始数据与旧档迁移。 | books、engine |
| `view/` | `projection.snapshot`、`public_progress`、`player_catalog`、`reference_service` 产生玩家可读数据。`map_view.atlas` 按到访记录投影地图。建卡目录与角色画像在此共享。 | books、engine、storage |
| `builder/` | `quick_build` 处理建卡，`growth_drafts` 处理升级和续选，靠引擎校验并结算。 | books、llm、engine、storage、view |
| `dm/` | `turns.run` 编排回合，`handbook_service.answer` 负责规则问答，`table_service` 管理牌桌。 | 以上七包 |
| `app.py`、`static/` | HTTP 路由与浏览器界面。前端经公开 API 获取角色、对话和战棋数据，地图弹窗经 `/api/maps/{book_id}/{map_id}` 读取玩家图片。 | app 可调用以上八包 |

## 封板清单（Frozen）

典籍、模型传输、规则引擎、已发布的战役脚本、存储、投影、建卡升级，以及 HTTP 与前端契约均已封板。修改这些模块需要明确授权。新增战役在 `adventures/<new>/` 扩展，复用登记与钩子契约。

## 日常活层（Active）

日常对话和提示词调优仅改 `dm/`。主持层通过公开入口读取角色、提交引擎操作、写入断点。新增生产代码使用规范包名。旧的 `dm.deepseek`、`dm.quick_build` 等路径转发到同一模块对象，保留旧调用与 mock。旧入口 `dm.persistence.public_progress` 转发至只读投影。

## 验证

在独立临时 `AIDM_SAVE` 下运行以下命令。架构测试检查九层导入白名单、存储／投影／建卡／主持包的内部导入环，以及旧路径的模块身份。

```sh
python -m unittest tests.test_architecture tests.test_protocol_completeness
python -m unittest discover -s tests -t .
python tools/qa_gate.py
```
