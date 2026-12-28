from __future__ import annotations

import logging
from typing import Dict, List

import pandas as pd
import requests

from config import Settings

logger = logging.getLogger(__name__)


def _fmt_yi(amount_yuan: float) -> str:
    return f"{amount_yuan / 1e8:.2f}亿"


def _truncate_50(text: str, max_len: int = 49) -> str:
    clean = " ".join(str(text).replace("\n", " ").split()).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + "…"


def _rule_summary(row: pd.Series) -> str:
    """无 LLM API Key 时的确定性摘要，严格控制 < 50 字。"""
    pct = float(row["pct_chg"])
    sign = "+" if pct >= 0 else ""
    turnover = f"{float(row['turnover']) / 1e8:.1f}亿"
    inflow = f"{float(row['net_inflow']) / 1e8:.2f}亿"
    news_cnt = int(row.get("news_count", 0))
    title = str(row.get("top_news_title", "")).strip()

    base = f"{sign}{pct:.2f}%，成交{turnover}，净流{inflow}"
    if news_cnt > 0 and title:
        remain = 48 - len(base) - 1
        if remain >= 6:
            short_title = title if len(title) <= remain else title[: remain - 1] + "…"
            return _truncate_50(f"{base}；{short_title}")
    elif news_cnt > 0:
        return _truncate_50(f"{base}，相关新闻{news_cnt}条。")
    return _truncate_50(f"{base}。")


def _llm_summary(row: pd.Series, cfg: Settings) -> str:
    """调用 OpenAI 兼容接口生成 <50 字单股摘要。"""
    endpoint = cfg.llm_base_url.rstrip("/") + "/chat/completions"
    prompt = (
        f"请用中文为A股股票 {row['name']}({row['code']}) 生成一句不超过45字的盘中热度摘要，"
        "不要标题、不要引号、不要换行。输入数据：\n"
        f"- 涨跌幅: {row['pct_chg']:.2f}%\n"
        f"- 成交额: {_fmt_yi(row['turnover'])}\n"
        f"- 主力资金净流入: {_fmt_yi(row['net_inflow'])}\n"
        f"- 当日新闻提及: {int(row.get('news_count', 0))} 条\n"
        f"- 关键新闻标题: {row.get('top_news_title', '暂无')}\n"
    )
    resp = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {cfg.llm_api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": cfg.llm_model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
            "max_tokens": 120,
        },
        timeout=20,
    )
    resp.raise_for_status()
    content = resp.json()["choices"][0]["message"]["content"]
    return _truncate_50(content, max_len=49)


def enrich_summaries(top_df: pd.DataFrame, cfg: Settings) -> List[Dict]:
    """生成标准化输出条目列表，每条均保证 summary 严格 < 50 字。"""
    items: List[Dict] = []
    use_llm = bool(cfg.llm_api_key)

    for _, row in top_df.iterrows():
        summary = ""
        if use_llm:
            try:
                summary = _llm_summary(row, cfg)
            except Exception as exc:
                logger.warning("%s LLM摘要失败(%s)，回退规则摘要", row["code"], exc)
        if not summary:
            summary = _rule_summary(row)

        assert len(summary) < 50, f"摘要长度超过限制: {len(summary)}"
        items.append(
            {
                "rank": int(row["rank"]),
                "code": str(row["code"]),
                "name": str(row["name"]),
                "price": round(float(row["price"]), 2),
                "pct_chg": round(float(row["pct_chg"]), 2),
                "turnover_yi": round(float(row["turnover"]) / 1e8, 2),
                "net_inflow_yi": round(float(row["net_inflow"]) / 1e8, 2),
                "news_count": int(row.get("news_count", 0)),
                "heat_score": float(row["heat_score"]),
                "summary": summary,
                "news_title": str(row.get("top_news_title", "")).strip() or "查看个股行情与资讯",
                "news_url": str(row.get("top_news_url", "")).strip()
                or f"https://quote.eastmoney.com/{'sh' if str(row['code']).startswith('6') else 'sz'}{row['code']}.html",
            }
        )
    return items
