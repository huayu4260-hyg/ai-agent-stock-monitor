# A股「AI Agent / 智能体」热度 Top10 自动化推送工作流

## 1. 架构流程图

```mermaid
flowchart TD
    A["定时触发器<br/>GitHub Actions: 0 3 * * 1-5<br/>(北京时间 11:00)"] --> B{"交易日历校验<br/>ak.tool_trade_date_hist_sina"}
    B -- "非交易日且未强制运行" --> Z["记录日志并退出"]
    B -- "交易日 / FORCE_RUN=true" --> C["概念板块匹配与抓取<br/>stock_board_concept_name_em<br/>stock_board_concept_cons_em"]
    C --> D["资金流向融合<br/>stock_individual_fund_flow_rank(今日)"]
    D --> E["预筛 Top25 抓取当日新闻<br/>stock_news_em"]
    E --> F["热度综合评分 (Min-Max 0-100)<br/>成交额40% + 涨跌幅30%<br/>+ 资金净流入20% + 新闻提及10%"]
    F --> G["排序取 Top10"]
    G --> H["摘要加工 (<50字) + 关键新闻链接<br/>LLM API 优先 / 规则模板兜底"]
    H --> I["并发多平台同步推送<br/>ThreadPoolExecutor"]
    I --> I1["企业微信 Webhook"]
    I --> I2["飞书交互卡片"]
    I --> I3["钉钉 Markdown + 加签"]
    I --> I4["Telegram Bot"]
    I --> I5["SMTP HTML 邮件"]
```

## 2. 项目结构

```text
ai_agent_stock_monitor/
├── .github/workflows/daily_report.yml  # GitHub Actions 定时任务
├── config.py                           # 环境变量、权重与板块关键词配置
├── fetcher.py                          # AKShare 数据抓取、交易日历、模拟数据
├── scorer.py                           # Min-Max 归一化与热度综合分计算
├── summarizer.py                       # <50字摘要生成（LLM + 规则兜底）
├── notifiers.py                        # 五平台并发推送器
├── main.py                             # CLI 主入口
├── requirements.txt                    # Python 依赖
└── .env.example                        # 环境变量模板
```

## 3. 本地调试与运行

```bash
# 1. 创建虚拟环境并安装依赖
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. 离线模拟测试（不发网络请求、不真推送）
python main.py --mock --dry-run --save-json output/mock_report.json

# 3. 联调真实推送通道（先用 mock 数据验证 Webhook 格式）
export FEISHU_WEBHOOK="你的飞书机器人Webhook"
python main.py --mock --channels feishu

# 4. 真实抓取 A 股行情并推送至所有已配置渠道
python main.py
```

## 4. 部署方式一：GitHub Actions（推荐，零服务器成本）

1. 将本项目推送到你的 GitHub 仓库（公开或私有均可）。
2. 进入仓库 **Settings → Secrets and variables → Actions**，按 `.env.example` 按需填入你要启用的渠道 Secret（未配置的渠道会自动跳过）。
3. 进入 **Actions → AI Agent A股热度 Top10 每日推送**，点击 **Run workflow**，可先勾选 `mock_mode=true` 验证推送格式与连通性。
4. 完成后每天北京时间 **11:00（UTC 03:00）** 自动执行（仅周一至周五且经 A 股交易日历二次校验）。

> **提示**：GitHub Actions 海外节点偶尔会遇到东方财富接口限流或超时；若遇到此类情况，可改用国内云服务器部署，或在 `fetcher.py` 中增加代理环境变量。

## 5. 部署方式二：Linux 服务器 Crontab

```bash
# 安装依赖后编写运行脚本 run.sh（先加载 .env）
crontab -e
# 每天北京时间 11:00 执行（假设服务器时区为 Asia/Shanghai）
0 11 * * 1-5 cd /opt/ai_agent_stock_monitor && set -a && . ./.env && set +a && /opt/ai_agent_stock_monitor/.venv/bin/python main.py >> /var/log/agent_stock.log 2>&1
```

## 6. 各平台密钥获取指引

- **企业微信**：群聊右上角 → 添加群机器人 → 复制 Webhook 地址填入 `WECOM_WEBHOOK`。
- **飞书**：群设置 → 群机器人 → 添加自定义机器人 → 复制 Webhook 填入 `FEISHU_WEBHOOK`；若开启签名校验，同时填入 `FEISHU_SECRET`。
- **钉钉**：群设置 → 机器人 → 添加自定义机器人 → 推荐选择「加签」→ 填入 `DINGTALK_WEBHOOK` 与 `DINGTALK_SECRET`。
- **Telegram**：通过 `@BotFather` 创建 Bot 获取 `TELEGRAM_BOT_TOKEN`，向 Bot 发送一条消息后调用 `getUpdates` 获取 `TELEGRAM_CHAT_ID`。
- **邮件（SMTP）**：以 QQ 邮箱为例，开启 POP3/SMTP 服务后使用 **授权码**（非登录密码）填入 `SMTP_PASSWORD`。
