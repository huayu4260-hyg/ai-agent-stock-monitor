from __future__ import annotations

import pandas as pd

from config import Settings


def _minmax_0_100(series: pd.Series) -> pd.Series:
    """将序列 Min-Max 归一化到 [0, 100]，避免常数列除零。"""
    s = pd.to_numeric(series, errors="coerce").fillna(0.0)
    min_v = s.min()
    max_v = s.max()
    if max_v == min_v:
        return pd.Series(50.0 if max_v != 0 else 0.0, index=s.index)
    return (s - min_v) / (max_v - min_v) * 100.0


def score_and_select_top(df: pd.DataFrame, cfg: Settings) -> pd.DataFrame:
    """
    按热度综合分排序并取 Top N：
      综合分 = 成交额归一化 * 40% + 涨跌幅归一化 * 30% + 资金净流入归一化 * 20% + 新闻提及归一化 * 10%
    """
    if df.empty:
        return df.copy()

    scored = df.copy()
    scored["score_turnover"] = _minmax_0_100(scored["turnover"])
    scored["score_pct_chg"] = _minmax_0_100(scored["pct_chg"])
    scored["score_net_inflow"] = _minmax_0_100(scored["net_inflow"])
    scored["score_news"] = _minmax_0_100(scored["news_count"])

    scored["heat_score"] = (
        scored["score_turnover"] * cfg.weight_turnover
        + scored["score_pct_chg"] * cfg.weight_pct_chg
        + scored["score_net_inflow"] * cfg.weight_net_inflow
        + scored["score_news"] * cfg.weight_news_count
    ).round(2)

    top_df = (
        scored.sort_values(by=["heat_score", "turnover"], ascending=[False, False])
        .head(cfg.top_n)
        .reset_index(drop=True)
    )
    top_df["rank"] = top_df.index + 1
    return top_df
