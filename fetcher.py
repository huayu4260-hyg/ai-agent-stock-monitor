from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

import pandas as pd
import requests

logger = logging.getLogger(__name__)
CST = timezone(timedelta(hours=8))

# 东方财富 push2 被限流/超时时的备用 AI Agent / 智能体核心成分股池
CORE_AI_AGENT_POOL: List[Tuple[str, str]] = [
    ("002230", "科大讯飞"),
    ("688111", "金山办公"),
    ("300033", "同花顺"),
    ("300418", "昆仑万维"),
    ("601360", "三六零"),
    ("000977", "浪潮信息"),
    ("600588", "用友网络"),
    ("300624", "万兴科技"),
    ("300496", "中科创达"),
    ("002415", "海康威视"),
    ("002261", "拓维信息"),
    ("688041", "海光信息"),
    ("000034", "神州数码"),
    ("300059", "东方财富"),
    ("002065", "东华软件"),
    ("300253", "卫宁健康"),
    ("300674", "宇信科技"),
    ("300339", "润和软件"),
    ("603019", "中科曙光"),
    ("300474", "景嘉微"),
]


def now_cst() -> datetime:
    return datetime.now(CST)


def is_a_share_trading_day(target_date: Optional[str] = None) -> bool:
    """判断指定日期（默认今日北京时间）是否为 A 股交易日。"""
    import akshare as ak

    date_str = target_date or now_cst().strftime("%Y-%m-%d")
    try:
        fn = getattr(ak, "calendar_trade_date_hist_sina", None) or ak.tool_trade_date_hist_sina
        trade_df = fn()
        trade_dates = set(pd.to_datetime(trade_df["trade_date"]).dt.strftime("%Y-%m-%d"))
        return date_str in trade_dates
    except Exception as exc:
        logger.warning("交易日历获取失败 (%s)，回退到工作日判断", exc)
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.weekday() < 5


def _safe_float(val, default: float = 0.0) -> float:
    try:
        if pd.isna(val):
            return default
        s = str(val).replace(",", "").replace("%", "").strip()
        if s in ("", "-", "--", "None"):
            return default
        return float(s)
    except Exception:
        return default


def resolve_concept_board_name(keywords: List[str]) -> str:
    """在东方财富概念板块列表中自动匹配 AI Agent / 智能体 板块名称。"""
    import akshare as ak

    boards_df = ak.stock_board_concept_name_em()
    names = boards_df["板块名称"].astype(str).tolist()

    for kw in keywords:
        for name in names:
            if name.lower() == kw.lower():
                return name
    for kw in keywords:
        for name in names:
            if kw.lower() in name.lower():
                return name

    raise ValueError(f"未在东方财富概念板块中匹配到关键词 {keywords}")


def _code_to_tencent_symbol(code: str) -> str:
    c = str(code).zfill(6)
    return f"sh{c}" if c.startswith(("6", "9")) else f"sz{c}"


def fetch_tencent_fallback_constituents() -> Tuple[str, pd.DataFrame]:
    """备用数据源：使用腾讯财经实时行情接口抓取核心 AI智能体 股票池。"""
    symbols = ",".join(_code_to_tencent_symbol(c) for c, _ in CORE_AI_AGENT_POOL)
    url = f"https://qt.gtimg.cn/q={symbols}"
    resp = requests.get(
        url,
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    resp.raise_for_status()
    resp.encoding = "gbk"

    rows = []
    name_fallback = dict(CORE_AI_AGENT_POOL)
    for line in resp.text.strip().split(";"):
        line = line.strip()
        if not line or '="' not in line:
            continue
        payload = line.split('="', 1)[1].rstrip('"')
        parts = payload.split("~")
        if len(parts) < 38:
            continue
        code = parts[2].zfill(6)
        name = parts[1] or name_fallback.get(code, code)
        price = _safe_float(parts[3])
        pct_chg = _safe_float(parts[32])
        turnover_yuan = _safe_float(parts[37]) * 10000.0  # 腾讯字段[37]单位为万元
        rows.append(
            {
                "code": code,
                "name": name,
                "price": price,
                "pct_chg": pct_chg,
                "turnover": turnover_yuan,
                "net_inflow": 0.0,
                "news_count": 0,
                "top_news_title": "查看个股实时新闻与资金流",
                "top_news_url": f"https://gu.qq.com/{_code_to_tencent_symbol(code)}/gp",
            }
        )

    if not rows:
        raise RuntimeError("腾讯备用行情接口未返回有效数据")
    logger.info("已通过腾讯财经备用接口获取 %d 只核心成分股实时行情", len(rows))
    return "AI智能体（腾讯实时降级）", pd.DataFrame(rows)


def fetch_board_constituents(keywords: List[str]) -> Tuple[str, pd.DataFrame]:
    """优先抓取东方财富概念板块成分股；若被限流/超时则自动切换腾讯实时行情。"""
    import akshare as ak

    try:
        board_name = resolve_concept_board_name(keywords)
        logger.info("已匹配概念板块: %s", board_name)

        cons_df = ak.stock_board_concept_cons_em(symbol=board_name)
        if cons_df.empty:
            raise ValueError(f"概念板块 [{board_name}] 返回成分股为空")

        out = pd.DataFrame()
        out["code"] = cons_df["代码"].astype(str).str.zfill(6)
        out["name"] = cons_df["名称"].astype(str)
        out["price"] = cons_df.get("最新价", 0).apply(_safe_float)
        out["pct_chg"] = cons_df.get("涨跌幅", 0).apply(_safe_float)
        out["turnover"] = cons_df.get("成交额", 0).apply(_safe_float)  # 单位：元
        out["net_inflow"] = 0.0
        out["news_count"] = 0
        out["top_news_title"] = ""
        out["top_news_url"] = ""
        return board_name, out
    except Exception as exc:
        logger.warning("东方财富板块接口不可用 (%s)，自动切换至腾讯实时行情备用源", exc)
        return fetch_tencent_fallback_constituents()


def merge_fund_flow(df: pd.DataFrame) -> pd.DataFrame:
    """通过东方财富个股资金流向排行接口补充今日主力资金净流入（元）。"""
    import akshare as ak

    try:
        ff_df = ak.stock_individual_fund_flow_rank(indicator="今日")
        ff_map: Dict[str, float] = {}
        for _, row in ff_df.iterrows():
            code = str(row.get("代码", "")).zfill(6)
            val = row.get("今日主力净流入-净额", row.get("主力净流入-净额", 0))
            ff_map[code] = _safe_float(val)
        df = df.copy()
        df["net_inflow"] = df["code"].map(lambda c: ff_map.get(c, 0.0))
        logger.info("已完成资金流向匹配，命中 %d/%d 只股票", (df["net_inflow"] != 0).sum(), len(df))
    except Exception as exc:
        logger.warning("资金流向数据获取失败 (%s)，将以 0 值降级继续", exc)
    return df


def fetch_stock_news_for_candidates(
    df: pd.DataFrame,
    candidate_limit: int = 25,
    sleep_sec: float = 0.25,
) -> pd.DataFrame:
    """为预筛选候选股抓取当日新闻提及次数与关键新闻链接。"""
    import akshare as ak

    today_str = now_cst().strftime("%Y-%m-%d")
    df = df.copy()

    prelim_indices = (
        df.assign(
            _prelim=df["turnover"].rank(pct=True) * 0.45
            + df["pct_chg"].rank(pct=True) * 0.35
            + df["net_inflow"].rank(pct=True) * 0.20
        )
        .sort_values("_prelim", ascending=False)
        .head(candidate_limit)
        .index
    )

    for idx in prelim_indices:
        code = df.at[idx, "code"]
        try:
            news_df = ak.stock_news_em(symbol=code)
            if news_df is None or news_df.empty:
                continue

            news_df = news_df.copy()
            time_col = "发布时间" if "发布时间" in news_df.columns else None
            title_col = "新闻标题" if "新闻标题" in news_df.columns else None
            url_col = "新闻链接" if "新闻链接" in news_df.columns else None

            if time_col:
                news_df["_is_today"] = news_df[time_col].astype(str).str.startswith(today_str)
                today_news = news_df[news_df["_is_today"]]
                selected_for_link = today_news if not today_news.empty else news_df.head(1)
                df.at[idx, "news_count"] = int(len(today_news))
            else:
                selected_for_link = news_df.head(1)
                df.at[idx, "news_count"] = int(len(news_df))

            if not selected_for_link.empty:
                first_row = selected_for_link.iloc[0]
                if title_col:
                    df.at[idx, "top_news_title"] = str(first_row.get(title_col, "")).strip()
                if url_col:
                    df.at[idx, "top_news_url"] = str(first_row.get(url_col, "")).strip()
        except Exception as exc:
            logger.debug("抓取 %s 新闻失败: %s", code, exc)
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    return df


def build_mock_dataset() -> Tuple[str, pd.DataFrame]:
    """生成用于本地离线联调与测试的模拟数据集（非真实实时行情）。"""
    rows = [
        ("002230", "科大讯飞", 54.80, 6.42, 48.6e8, 3.85e8, 8, "星火智能体平台新增企业级多Agent编排能力", "https://finance.eastmoney.com/example/002230"),
        ("688111", "金山办公", 312.50, 5.18, 31.2e8, 2.40e8, 6, "WPS AI Agent 企业协作助手正式开启公测", "https://finance.eastmoney.com/example/688111"),
        ("300033", "同花顺", 286.40, 4.95, 39.8e8, 1.92e8, 7, "问财金融智能体接入机构投研自动化工作流", "https://finance.eastmoney.com/example/300033"),
        ("002415", "海康威视", 33.90, 2.35, 22.1e8, 1.15e8, 4, "工业视觉AI智能体落地多个智能制造园区", "https://finance.eastmoney.com/example/002415"),
        ("300418", "昆仑万维", 42.15, 7.80, 35.4e8, 2.75e8, 9, "天工Agent框架发布更新，支持长任务规划", "https://finance.eastmoney.com/example/300418"),
        ("601360", "三六零", 11.24, 3.88, 26.5e8, 1.38e8, 5, "企业安全智能体方案中标政企数字化项目", "https://finance.eastmoney.com/example/601360"),
        ("300496", "中科创达", 68.30, 4.21, 18.9e8, 0.96e8, 3, "端侧AI Agent座舱方案完成主流芯片适配", "https://finance.eastmoney.com/example/300496"),
        ("000977", "浪潮信息", 51.60, 3.12, 41.2e8, 1.62e8, 5, "AI算力集群支撑大模型智能体高并发推理", "https://finance.eastmoney.com/example/000977"),
        ("600588", "用友网络", 15.88, 5.45, 19.7e8, 1.08e8, 6, "YonGPT智能体覆盖财务审核与供应链调度", "https://finance.eastmoney.com/example/600588"),
        ("300624", "万兴科技", 79.20, 6.10, 15.6e8, 0.84e8, 4, "创意视频生成Agent升级多镜头脚本编排", "https://finance.eastmoney.com/example/300624"),
        ("002261", "拓维信息", 21.40, 1.85, 14.2e8, 0.35e8, 2, "算力底座及行业智能体联合方案发布", "https://finance.eastmoney.com/example/002261"),
        ("688041", "海光信息", 136.00, 1.12, 24.0e8, 0.42e8, 2, "DCU生态持续完善AI智能体推理加速", "https://finance.eastmoney.com/example/688041"),
    ]
    df = pd.DataFrame(
        rows,
        columns=[
            "code", "name", "price", "pct_chg", "turnover",
            "net_inflow", "news_count", "top_news_title", "top_news_url",
        ],
    )
    return "AI智能体（模拟数据）", df
