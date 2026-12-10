# StudyAgent · 基于大语言模型与工具调用的智能学习助理

《软件工程》实验三（项目代号 StudyAgent）。单 Agent + 三个真实工具 + 用户确认写入 + 20 例可复现评估。

- 自然语言查课程作业、查待办、按每天可用时间排学习计划
- 创建待办走“草案 → 用户确认 → 真实写库”流程，未确认不写库
- 每次工具调用（参数、返回、错误码、耗时）落在 JSONL 日志里，可回放

## 一、快速开始

```bash
# 1. 依赖（Python 3.11+）
python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

# 2. 初始化数据库（写入附录 C.1 的固定测试数据）
python init_db.py --reset

# 3. 配置模型（任何兼容 OpenAI 接口的服务均可）
copy .env.example .env           # 然后填入 LLM_API_KEY
```

`.env` 示例：

```ini
LLM_API_KEY=sk-xxxxxxxx
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat
```

### 运行

```bash
python chat_cli.py                # 命令行对话
python chat_cli.py --show-trace   # 同时打印工具轨迹
python webapp.py                  # Web 聊天界面 http://127.0.0.1:5000
```

命令行内：`/trace` 查看上一轮轨迹，`/reset` 清空上下文，`/quit` 退出。

### 测试

```bash
python -m pytest -q               # 46 项：工具层 + Agent 护栏 + 20 例评估
python -m eval.run_eval           # 生成 docs/评估报告.md 与 docs/eval_results.json
```

`pytest` 与 `eval.run_eval` 都不需要模型密钥：它们使用 `ScriptedLLM`（按脚本返回工具调用）驱动**同一套** Agent 循环、工具层、确认闸门与日志，因此断言的是真实代码路径，而不是模型自由发挥的结果。

## 二、目录结构

```
计科2班_217_StudyAgent/
├── agent.py            # Agent 主循环、确认闸门、轨迹日志 Tracer
├── tools.py            # 三个工具的 Schema、参数校验、写操作双层保护
├── db.py               # SQLite 访问层（assignments / tasks）与种子数据
├── init_db.py          # 建库脚本（--reset 重建）
├── llm.py              # OpenAI 兼容客户端 + 离线 ScriptedLLM
├── chat_cli.py         # 命令行界面
├── webapp.py           # Flask 聊天界面
├── templates/index.html
├── eval/
│   ├── cases.py        # 附录 C.2 的 20 条用例定义
│   ├── checks.py       # 客观判据（工具轨迹 / 数据溯源 / 时间上限）
│   ├── plan.py         # 确定性排程器（离线回归用）
│   ├── runner.py       # 逐例独立数据库 + 独立日志执行
│   └── run_eval.py     # 生成评估报告
├── tests/              # pytest：工具层、Agent 护栏、20 例回归
├── docs/
│   ├── Agent设计说明.md
│   └── 评估报告.md      # 20 例实际回复 + 工具轨迹 + 判据证据
├── data/study.db       # 运行后生成
├── logs/               # 运行后生成，JSONL 轨迹
├── AI_DEV_LOG.md
├── requirements.txt
└── .env.example
```

## 三、工具接口

| 工具 | 参数（都可选/必填见下） | 行为 | 返回 |
| --- | --- | --- | --- |
| `get_assignments` | `course` 可选、`due_before` 可选、`status` 可选（未完成/已提交） | 查 assignments 表 | `{ok, query, count, items[]}` |
| `get_tasks` | `status` 可选（待完成/进行中/已完成）、`course` 可选、`priority` 可选（高/中/低） | 查 tasks 表 | `{ok, query, count, items[]}` |
| `create_task` | `title` 必填、`due_at` 必填（YYYY-MM-DD）、`course`、`priority` | 校验参数、查重、确认后写库 | `{ok, task_id, task}` 或 `{ok:false, error_code, error_msg}` |

错误码：`MISSING_FIELD`、`INVALID_TYPE`、`INVALID_LENGTH`、`INVALID_ENUM`、`INVALID_DATE`、`DUPLICATE_TASK`、`CONFIRMATION_REQUIRED`、`TIMEOUT`、`TOOL_FAILED`、`UNKNOWN_TOOL`、`INVALID_ARGS`、`INTERNAL_ERROR`。

## 四、写操作是怎么被管住的

1. 模型调用 `create_task` 时，Agent 只调用 `probe_create` 做校验与查重，把参数登记为**待确认草案**，返回 `PENDING_USER_CONFIRMATION`，并提示模型“不得声称已创建”。
2. 用户回复确认（`确认`/`可以`/`好的`…），Agent 才逐条调用 `create_task(confirmed=True, approved=True)`；`approved` 是参数哈希登记在授权集合里的令牌，防止换参数绕过确认。
3. 用户回复拒绝（`不用`/`先别`/`取消`…），草案直接丢弃，数据库零变化。
4. 工具报错原样回灌模型并在回答中保留失败项，避免“编造成功”。

## 五、演示录屏

仓库根目录的 `软件演示.mp4`（1280×720，约 26 秒）演示了一次完整会话：查下周作业 → 查已有待办 →
按每天 2 小时排计划 → 请求创建待办 → 用户确认后写入 → 复查待办数量变化。

```bash
python demo.py                                   # 控制台回放同一段会话
python demo.py --json docs/demo_session.json     # 导出逐行脚本（录屏渲染用）
```

`demo.py` 使用脚本化决策（未配置模型密钥时的回放方式），Agent 循环、工具参数校验、SQLite 读写、
确认闸门与日志均为真实执行；配置 `LLM_API_KEY` 后可直接用 `chat_cli.py` 做真实模型对话。

## 六、已知限制

- 只做单 Agent、单用户；没有鉴权、没有删除/修改工具（越权请求会被拒绝并说明边界）。
- 离线回归用脚本化决策代替模型，因此它验证的是“工具层 + 护栏 + 事实一致性”，模型自由发挥的效果需要在有密钥的环境用 `chat_cli.py` / `webapp.py` 现场演示。
- 计划生成是“按截止日期先后来排、每日不超上限”的贪心策略，没有考虑课程难度与个人偏好。
- SQLite 单文件，适合本地演示，不支持并发写入。