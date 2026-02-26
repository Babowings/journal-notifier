# Journal Notifier

每日自动检查订阅期刊的 RSS 更新，通过 AI 筛选与你研究方向相关的论文，生成中文摘要后推送至 **QQ 机器人** 或 **邮箱**。

## 功能概览

- **RSS 订阅监控** — 自动抓取已配置期刊的 RSS feed，筛选指定天数内的新论文
- **关键词过滤** — 按作者、标题、摘要设置正则关键词规则，精准过滤
- **AI 相关性评分** — 调用 LLM（OpenAI 兼容 API）对论文与你的研究方向进行语义相关性打分，只保留高相关论文
- **AI 中文摘要** — 自动生成每篇论文的中文总结（含潜在影响分析）
- **多渠道推送** — 支持 QQ 机器人（qq-botpy SDK）和 SMTP 邮件，可同时开启
- **去重机制** — 基于 URL / DOI / 标题的同批次去重 + 日志化历史去重，避免重复推送
- **定时调度** — 基于 APScheduler，每天定时自动执行
- **Web 管理面板** — 内置 FastAPI Web UI，可在浏览器中管理期刊、关键词、设置和手动触发运行

## 快速开始

### 1. 环境要求

- Python ≥ 3.10
- 一个 OpenAI 兼容 API 的 Key（如阿里云 [DashScope](https://dashscope.aliyuncs.com/)、[OpenRouter](https://openrouter.ai/)、DeepSeek 等）
- **（可选）** QQ 机器人 AppID/Secret（从 [q.qq.com](https://q.qq.com) 申请）
- **（可选）** 一个可用的 SMTP 邮箱账号

### 2. 克隆与安装

```bash
git clone <your-repo-url> journal-notifier
cd journal-notifier
```

**方式一：使用 uv（推荐）**

```bash
# 安装 uv（如未安装）
pip install uv

# 创建虚拟环境并安装依赖（一步完成）
uv sync

# 激活环境
# Linux / macOS
source .venv/bin/activate
# Windows
.venv\Scripts\activate
```

**方式二：使用 pip**

```bash
# 创建虚拟环境
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows
.venv\Scripts\activate

# 安装依赖
pip install -r requirements.txt

# 或以可编辑模式安装（注册 CLI 命令）
pip install -e .
```

### 3. 配置

```bash
cp .env.example .env
```

编辑 `.env`，填写必要配置项：

| 配置项 | 说明 | 必填 |
|--------|------|------|
| `LLM_API_KEY` | LLM API 密钥 | ✅ |
| `LLM_BASE_URL` | API 地址（默认 OpenRouter） | 按需 |
| `LLM_MODEL` | 模型名称（如 `deepseek/deepseek-chat`） | ✅ |
| `LLM_RELEVANCE_TOPIC` | 你的研究方向（如 `社交媒体传播、新媒体与青年文化`） | 推荐 |
| `LLM_RELEVANCE_SCORE_THRESHOLD` | 相关性阈值 0-1，越高越严格（默认 0.70） | 可选 |
| `DAYS_BACK` | 回溯天数，抓取多少天内的更新（默认 1） | 可选 |
| `NOTIFY_QQ` | 是否启用 QQ 推送（`true`/`false`） | 至少开启一个 |
| `NOTIFY_EMAIL` | 是否启用邮件推送（`true`/`false`） | 至少开启一个 |

**QQ 推送额外配置（当 `NOTIFY_QQ=true`）：**

| 配置项 | 说明 |
|--------|------|
| `QQ_APP_ID` | QQ 机器人 AppID |
| `QQ_APP_SECRET` | QQ 机器人 AppSecret |
| `QQ_TARGET_OPENID` | 推送目标的 openid（私聊）或 group_openid（群聊） |
| `QQ_TARGET_TYPE` | `private`（私聊，默认）或 `group`（群聊） |

**邮件推送额外配置（当 `NOTIFY_EMAIL=true`）：**

| 配置项 | 说明 |
|--------|------|
| `SMTP_HOST` | SMTP 服务器地址（默认 `smtp.qq.com`） |
| `SMTP_PORT` | 端口（默认 465） |
| `SMTP_USER` | 登录用户名 |
| `SMTP_PASSWORD` | 登录密码或授权码 |
| `EMAIL_FROM` | 发件人地址（默认同 SMTP_USER） |
| `EMAIL_TO` | 收件人地址，多个用逗号分隔 |

### 4. 添加期刊

编辑 `data/journals.json`，添加你想关注的期刊 RSS 源：

```json
[
  {
    "name": "New Media & Society",
    "rss_url": "https://journals.sagepub.com/action/showFeed?ui=0&mi=ehikzz&ai=2b4&jc=nmsa&type=etoc&feed=rss"
  },
  {
    "name": "新闻与传播研究",
    "rss_url": "https://rss.cnki.net/knavi/rss/YANJ"
  }
]
```

> **提示：** 也可以通过 Web 管理面板添加和管理期刊，无需手动编辑 JSON。

### 5. 设置关键词过滤（可选）

编辑 `data/keywords.json`，按作者 / 标题 / 摘要分类添加正则表达式：

```json
{
  "author": ["张三", "Li.*Wei"],
  "title": ["social media", "新媒体"],
  "abstract": ["youth culture", "青年"]
}
```

匹配逻辑：各分类之间为 **OR** 关系（命中任一分类即保留）。值支持 Python 正则语法。

> 留空不设关键词则跳过此过滤步骤，仅依赖 AI 相关性评分过滤。

## 使用方式

### 命令行（CLI）

> 以下命令假设已通过 `pip install -e .` 安装。未安装时，将 `journal-notifier` 替换为 `python -m journal_notifier` 即可。

```bash
# 立即运行一次（抓取 → 过滤 → 摘要 → 推送）
journal-notifier --once
python -m journal_notifier --once       # 等价写法

# 定时模式（按 .env 中的 RUN_TIME 每天自动执行，阻塞运行）
journal-notifier --schedule

# 测试推送通道是否正常
journal-notifier --test-email
journal-notifier --test-qq

# 跳过历史去重（重新推送之前已发送过的论文）
journal-notifier --once --include-sent-papers
```

### Web 管理面板

> 以下命令假设已通过 `pip install -e .` 安装。未安装时，将 `journal-notifier-web` 替换为 `python -m journal_notifier.server` 即可。

```bash
# 启动 Web UI（默认端口 420）
journal-notifier-web
python -m journal_notifier.server       # 等价写法

# 同时开启每日定时调度
journal-notifier-web --schedule

# 自定义端口
journal-notifier-web --port 9000
```

访问 `http://localhost:420`，即可在浏览器中：

- 📊 查看仪表盘（关注期刊数、关键词数、推送通道状态）
- 📖 管理期刊订阅（增删 RSS 源）
- 🔑 管理关键词过滤规则
- ⚙️ 修改推送设置（通道开关、研究方向、定时时间等）
- ▶️ 手动触发运行

## 工作流程

```
RSS Feeds → 抓取新论文 → 去重 → 关键词过滤 → AI 相关性评分 → AI 中文摘要 → 推送通知
                                                    ↓
                                            记录到日志（防重复推送）
```

1. 从 `data/journals.json` 读取 RSS 源，抓取 `DAYS_BACK` 天内的新论文
2. 基于 URL / DOI / 标题进行去重
3. **（可选）** 按 `data/keywords.json` 中的规则过滤
4. **（可选）** 查看历史日志，跳过已推送过的论文
5. **（可选）** 调用 LLM 对每篇论文与 `LLM_RELEVANCE_TOPIC` 进行相关性打分，过滤低相关论文
6. 调用 LLM 为每篇论文生成中文摘要
7. 通过已开启的通道（QQ / 邮件）推送结果
8. 将本次匹配的论文记入 `logs/matched_papers.log`
9. 运行日志持久化保存至 `logs/journal_notifier.log`

## 项目结构

```
journal-notifier/
├── .env.example            # 环境变量模板
├── pyproject.toml          # 项目元数据与依赖
├── requirements.txt        # pip 依赖
├── data/
│   ├── journals.json       # 期刊 RSS 源配置
│   └── keywords.json       # 关键词过滤规则
├── logs/                   # 运行日志与推送记录
│   ├── journal_notifier.log  # 运行日志（自动生成）
│   └── matched_papers.log    # 已推送论文记录（自动生成）
└── src/journal_notifier/
    ├── __init__.py          # 包初始化（加载日志模块）
    ├── __main__.py          # python -m 入口
    ├── cli.py               # CLI 入口与运行管线
    ├── config.py            # 配置加载（.env）
    ├── dedup.py             # 论文去重与日志过滤
    ├── keywords.py          # 关键词规则匹配
    ├── log.py               # 日志初始化（文件 + 终端）
    ├── models.py            # Paper 数据模型
    ├── relevance.py         # LLM 相关性评分
    ├── scheduler.py         # APScheduler 定时调度
    ├── server.py            # FastAPI Web UI 与 API
    ├── summarize.py         # LLM 摘要生成（含重试）
    ├── utils.py             # 工具函数
    ├── notifiers/
    │   ├── base.py          # 通知器抽象基类
    │   ├── email_notifier.py
    │   └── qq_bot.py
    ├── sources/
    │   └── rss.py           # RSS 数据源
    └── static/              # Web UI 前端文件
        ├── index.html
        ├── style.css
        ├── app.js
        └── icon.png
```

## 常见问题

**Q: 如何找到期刊的 RSS 链接？**

- 中文期刊（知网）：`https://rss.cnki.net/knavi/rss/<期刊代号>`，期刊代号可在知网期刊页面 URL 中找到
- 英文期刊：大多数出版商（Sage、Wiley、Taylor & Francis 等）在期刊页面提供 RSS/Atom feed 链接

**Q: LLM API 支持哪些服务？**

任何兼容 OpenAI Chat Completions API 的服务均可使用。修改 `LLM_BASE_URL` 即可切换：
- 阿里云 DashScope: `https://dashscope.aliyuncs.com/compatible-mode/v1`
- OpenRouter: `https://openrouter.ai/api/v1`（默认）
- OpenAI: `https://api.openai.com/v1`
- DeepSeek: `https://api.deepseek.com/v1`
- 本地 Ollama: `http://localhost:11434/v1`

**Q: 不设置 `LLM_RELEVANCE_TOPIC` 会怎样？**

跳过 AI 相关性过滤，所有通过关键词过滤的论文都会被推送。

**Q: 如何只使用邮件不使用 QQ？**

在 `.env` 中设置 `NOTIFY_EMAIL=true`、`NOTIFY_QQ=false`，并填写 SMTP 相关配置即可。`qq-botpy` 依赖不会被加载。

## License

MIT
