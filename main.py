from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from config import settings
from fetcher import (
    build_mock_dataset,
    fetch_board_constituents,
    fetch_stock_news_for_candidates,
    is_a_share_trading_day,
    merge_fund_flow,
    now_cst,
)
from notifiers import format_markdown, push_all_channels
from scorer import score_and_select_top
from summarizer import enrich_summaries

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
)
logger = logging.getLogger("main")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="A股 AI智能体概念板块热度 Top10 自动推送")
    parser.add_argument("--mock", action="store_true", help="使用本地模拟数据调试")
    parser.add_argument("--dry-run", action="store_true", help="仅打印输出，不实际调用推送接口")
    parser.add_argument("--channels", type=str, default="", help="指定渠道，逗号分隔（如 feishu,wecom）")
    parser.add_argument("--save-json", type=str, default="", help="将结果 JSON 保存到指定路径")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    report_time = now_cst().strftime("%Y-%m-%d %H:%M")

    if not args.mock and not settings.force_run:
        if not is_a_share_trading_day():
            logger.info("今日 (%s) 非 A 股交易日，跳过执行（如需强制运行请设置 FORCE_RUN=true）。", report_time[:10])
            return

    if args.mock:
        logger.info("启用模拟数据模式 (--mock)")
        board_name, raw_df = build_mock_dataset()
    else:
        board_name, raw_df = fetch_board_constituents(settings.board_keywords)
        raw_df = merge_fund_flow(raw_df)
        raw_df = fetch_stock_news_for_candidates(
            raw_df,
            candidate_limit=settings.news_candidate_limit,
        )

    top_df = score_and_select_top(raw_df, settings)
    items = enrich_summaries(top_df, settings)

    if args.save_json:
        out_path = Path(args.save_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {"board_name": board_name, "report_time": report_time, "items": items},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        logger.info("已保存结果至 %s", out_path)

    md_preview = format_markdown(board_name, report_time, items)
    print(md_preview)

    if args.dry_run:
        logger.info("Dry-run 模式：跳过实际推送。")
        return

    only_channels = [c.strip().lower() for c in args.channels.split(",") if c.strip()] or None
    results = push_all_channels(settings, board_name, report_time, items, only_channels=only_channels)
    if not results:
        logger.warning("未检测到任何已配置的推送渠道，请检查环境变量或 .env。")
    else:
        for ch, ok, msg in results:
            print(f"[推送结果] {ch}: {'成功' if ok else '失败'} - {msg}")


if __name__ == "__main__":
    main()
