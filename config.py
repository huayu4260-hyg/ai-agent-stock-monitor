import os
from dataclasses import dataclass, field
from typing import List


@dataclass
class Settings:
    # 板块匹配关键词（按优先级匹配东方财富概念板块名称）
    board_keywords: List[str] = field(
        default_factory=lambda: ["AI智能体", "智能体", "AI Agent", "AIAgent"]
    )
    top_n: int = int(os.getenv("TOP_N") or "10")
    news_candidate_limit: int = int(os.getenv("NEWS_CANDIDATE_LIMIT") or "25")
    # 预筛选抓新闻的股票数量（避免对全板块百余只股票逐个请求触发限流）
    news_candidate_limit: int = int(os.getenv("NEWS_CANDIDATE_LIMIT", "25"))
    # 非交易日是否跳过（可通过 FORCE_RUN=true 强制运行）
    force_run: bool = os.getenv("FORCE_RUN", "false").lower() == "true"

    # 热度综合分权重（合计 1.0）
    weight_turnover: float = 0.40   # 成交额
    weight_pct_chg: float = 0.30    # 涨跌幅
    weight_net_inflow: float = 0.20 # 主力资金净流入
    weight_news_count: float = 0.10 # 当日新闻提及

    # LLM 摘要配置（兼容 OpenAI / DeepSeek / 通义千问等接口）
    llm_api_key: str = os.getenv("LLM_API_KEY", os.getenv("OPENAI_API_KEY", ""))
    llm_base_url: str = os.getenv("LLM_BASE_URL") or "https://api.openai.com/v1"
    llm_model: str = os.getenv("LLM_MODEL") or "gpt-4o-mini"

    # 企业微信群机器人 Webhook
    wecom_webhook: str = os.getenv("WECOM_WEBHOOK", "")

    # 飞书群机器人 Webhook（可选加签密钥）
    feishu_webhook: str = os.getenv("FEISHU_WEBHOOK", "")
    feishu_secret: str = os.getenv("FEISHU_SECRET", "")

    # 钉钉群机器人 Webhook（可选加签密钥）
    dingtalk_webhook: str = os.getenv("DINGTALK_WEBHOOK", "")
    dingtalk_secret: str = os.getenv("DINGTALK_SECRET", "")

    # Telegram Bot
    telegram_bot_token: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id: str = os.getenv("TELEGRAM_CHAT_ID", "")

    # SMTP 邮件配置
    smtp_port: int = int(os.getenv("SMTP_PORT") or "465")
    smtp_port: int = int(os.getenv("SMTP_PORT", "465"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    email_from: str = os.getenv("EMAIL_FROM", "")
    email_to: str = os.getenv("EMAIL_TO", "")  # 多个收件人用逗号分隔


settings = Settings()
