from __future__ import annotations

import base64
import hashlib
import hmac
import html
import logging
import smtplib
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, List, Optional, Tuple

import requests

from config import Settings

logger = logging.getLogger(__name__)


def format_markdown(board_name: str, report_time: str, items: List[Dict]) -> str:
    lines = [
        f"### A股「{board_name}」热度 Top {len(items)}",
        f"> 时间：{report_time}（北京时间）",
        "> 权重：成交额40% + 涨跌幅30% + 主力净流入20% + 新闻10%",
        "",
    ]
    for it in items:
        sign = "+" if it["pct_chg"] >= 0 else ""
        lines.append(
            f"**{it['rank']}. {it['name']}({it['code']})**｜分 `{it['heat_score']}`｜"
            f"`{sign}{it['pct_chg']:.2f}%`｜成交 `{it['turnover_yi']}亿`｜净流 `{it['net_inflow_yi']}亿`"
        )
        lines.append(f"- 摘要：{it['summary']}")
        lines.append(f"- 新闻：[{it['news_title']}]({it['news_url']})")
        lines.append("")
    lines.append("数据来源：东方财富/AKShare，仅供参考，不构成投资建议。")
    return "\n".join(lines)


def format_html(board_name: str, report_time: str, items: List[Dict]) -> str:
    rows_html = []
    for it in items:
        sign = "+" if it["pct_chg"] >= 0 else ""
        color = "#d93025" if it["pct_chg"] >= 0 else "#188038"
        rows_html.append(
            f"""
            <tr>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:center;">{it['rank']}</td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;"><b>{html.escape(it['name'])}</b><br><span style="color:#6b7280;font-size:12px;">{it['code']}</span></td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;font-weight:bold;">{it['heat_score']}</td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;color:{color};font-weight:bold;">{sign}{it['pct_chg']:.2f}%</td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{it['turnover_yi']}亿</td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;text-align:right;">{it['net_inflow_yi']}亿</td>
              <td style="padding:8px;border-bottom:1px solid #e5e7eb;font-size:13px;">{html.escape(it['summary'])}<br><a href="{html.escape(it['news_url'])}" style="color:#2563eb;text-decoration:none;">🔗 {html.escape(it['news_title'])}</a></td>
            </tr>"""
        )
    return f"""
    <div style="font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,'PingFang SC','Microsoft YaHei',sans-serif;max-width:860px;margin:0 auto;color:#111827;">
      <h2 style="margin-bottom:4px;">A股「{html.escape(board_name)}」热度 Top {len(items)}</h2>
      <p style="color:#6b7280;font-size:13px;margin-top:0;">更新时间：{html.escape(report_time)}（北京时间） ｜ 权重：成交额40% + 涨跌幅30% + 资金净流入20% + 新闻提及10%</p>
      <table style="width:100%;border-collapse:collapse;font-size:14px;">
        <thead>
          <tr style="background:#f3f4f6;">
            <th style="padding:8px;text-align:center;">#</th>
            <th style="padding:8px;text-align:left;">股票</th>
            <th style="padding:8px;text-align:right;">综合分</th>
            <th style="padding:8px;text-align:right;">涨跌幅</th>
            <th style="padding:8px;text-align:right;">成交额</th>
            <th style="padding:8px;text-align:right;">净流入</th>
            <th style="padding:8px;text-align:left;">摘要与关键新闻</th>
          </tr>
        </thead>
        <tbody>{''.join(rows_html)}</tbody>
      </table>
      <p style="color:#9ca3af;font-size:12px;margin-top:12px;">数据来源：东方财富 / AKShare，仅供研究监控参考，不构成投资建议。</p>
    </div>"""


def send_wecom(cfg: Settings, board_name: str, report_time: str, items: List[Dict]) -> None:
    if not cfg.wecom_webhook:
        raise RuntimeError("未配置 WECOM_WEBHOOK")
    md = format_markdown(board_name, report_time, items)
    # 企业微信 Markdown 限制 4096 字节，超长时按行截断
    if len(md.encode("utf-8")) > 3950:
        md = md.encode("utf-8")[:3900].decode("utf-8", errors="ignore") + "\n…（已截断）"
    resp = requests.post(
        cfg.wecom_webhook,
        json={"msgtype": "markdown", "markdown": {"content": md}},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("errcode", 0) != 0:
        raise RuntimeError(f"企业微信返回错误: {data}")


def _feishu_sign(secret: str, timestamp: str) -> str:
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    return base64.b64encode(hmac_code).decode("utf-8")


def send_feishu(cfg: Settings, board_name: str, report_time: str, items: List[Dict]) -> None:
    if not cfg.feishu_webhook:
        raise RuntimeError("未配置 FEISHU_WEBHOOK")
    md_body = []
    for it in items:
        sign = "+" if it["pct_chg"] >= 0 else ""
        md_body.append(
            f"**{it['rank']}. {it['name']}({it['code']})**  分 `{it['heat_score']}` | "
            f"`{sign}{it['pct_chg']:.2f}%` | 成交 `{it['turnover_yi']}亿` | 净流 `{it['net_inflow_yi']}亿`\n"
            f"摘要：{it['summary']}\n"
            f"新闻：[{it['news_title']}]({it['news_url']})"
        )
    payload: Dict = {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text", "content": f"A股「{board_name}」热度 Top {len(items)}"},
                "subtitle": {"tag": "plain_text", "content": f"{report_time} 北京时间 | 40%成交+30%涨跌+20%净流+10%新闻"},
                "template": "blue",
            },
            "elements": [
                {"tag": "div", "text": {"tag": "lark_md", "content": "\n\n".join(md_body)}},
                {"tag": "hr"},
                {"tag": "note", "elements": [{"tag": "plain_text", "content": "数据来源：东方财富/AKShare，仅供参考，不构成投资建议。"}]},
            ],
        },
    }
    if cfg.feishu_secret:
        ts = str(int(time.time()))
        payload["timestamp"] = ts
        payload["sign"] = _feishu_sign(cfg.feishu_secret, ts)
    resp = requests.post(cfg.feishu_webhook, json=payload, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if data.get("code", data.get("StatusCode", 0)) != 0:
        raise RuntimeError(f"飞书返回错误: {data}")


def _dingtalk_signed_url(webhook: str, secret: str) -> str:
    if not secret:
        return webhook
    timestamp = str(round(time.time() * 1000))
    string_to_sign = f"{timestamp}\n{secret}"
    hmac_code = hmac.new(secret.encode("utf-8"), string_to_sign.encode("utf-8"), digestmod=hashlib.sha256).digest()
    sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
    sep = "&" if "?" in webhook else "?"
    return f"{webhook}{sep}timestamp={timestamp}&sign={sign}"


def send_dingtalk(cfg: Settings, board_name: str, report_time: str, items: List[Dict]) -> None:
    if not cfg.dingtalk_webhook:
        raise RuntimeError("未配置 DINGTALK_WEBHOOK")
    url = _dingtalk_signed_url(cfg.dingtalk_webhook, cfg.dingtalk_secret)
    md = format_markdown(board_name, report_time, items)
    resp = requests.post(
        url,
        json={"msgtype": "markdown", "markdown": {"title": f"AI智能体热度Top{len(items)}", "text": md}},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("errcode", 0) != 0:
        raise RuntimeError(f"钉钉返回错误: {data}")


def send_telegram(cfg: Settings, board_name: str, report_time: str, items: List[Dict]) -> None:
    if not (cfg.telegram_bot_token and cfg.telegram_chat_id):
        raise RuntimeError("未配置 TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID")
    lines = [
        f"<b>A股「{html.escape(board_name)}」热度 Top {len(items)}</b>",
        f"<i>{html.escape(report_time)}（北京时间）</i>\n",
    ]
    for it in items:
        sign = "+" if it["pct_chg"] >= 0 else ""
        lines.append(
            f"<b>{it['rank']}. {html.escape(it['name'])}({it['code']})</b> "
            f"分 <code>{it['heat_score']}</code> | <code>{sign}{it['pct_chg']:.2f}%</code> | "
            f"成交 {it['turnover_yi']}亿 | 净流 {it['net_inflow_yi']}亿\n"
            f"摘要：{html.escape(it['summary'])}\n"
            f"新闻：<a href=\"{html.escape(it['news_url'])}\">{html.escape(it['news_title'])}</a>\n"
        )
    api_url = f"https://api.telegram.org/bot{cfg.telegram_bot_token}/sendMessage"
    resp = requests.post(
        api_url,
        json={
            "chat_id": cfg.telegram_chat_id,
            "text": "\n".join(lines)[:4050],
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        },
        timeout=15,
    )
    resp.raise_for_status()
    if not resp.json().get("ok"):
        raise RuntimeError(f"Telegram返回错误: {resp.text}")


def send_email(cfg: Settings, board_name: str, report_time: str, items: List[Dict]) -> None:
    if not (cfg.smtp_host and cfg.smtp_user and cfg.smtp_password and cfg.email_to):
        raise RuntimeError("未完整配置 SMTP 邮件参数")
    recipients = [x.strip() for x in cfg.email_to.split(",") if x.strip()]
    sender = cfg.email_from or cfg.smtp_user

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"[A股监控] {board_name} 热度 Top {len(items)} ({report_time[:10]})"
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg.attach(MIMEText(format_markdown(board_name, report_time, items), "plain", "utf-8"))
    msg.attach(MIMEText(format_html(board_name, report_time, items), "html", "utf-8"))

    if cfg.smtp_port == 465:
        with smtplib.SMTP_SSL(cfg.smtp_host, cfg.smtp_port, timeout=20) as server:
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.sendmail(sender, recipients, msg.as_string())
    else:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20) as server:
            server.starttls()
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.sendmail(sender, recipients, msg.as_string())


CHANNEL_HANDLERS = {
    "wecom": (lambda c: bool(c.wecom_webhook), send_wecom),
    "feishu": (lambda c: bool(c.feishu_webhook), send_feishu),
    "dingtalk": (lambda c: bool(c.dingtalk_webhook), send_dingtalk),
    "telegram": (lambda c: bool(c.telegram_bot_token and c.telegram_chat_id), send_telegram),
    "email": (lambda c: bool(c.smtp_host and c.smtp_user and c.smtp_password and c.email_to), send_email),
}


def push_all_channels(
    cfg: Settings,
    board_name: str,
    report_time: str,
    items: List[Dict],
    only_channels: Optional[List[str]] = None,
) -> List[Tuple[str, bool, str]]:
    """并发同步推送到所有已启用渠道，单通道失败不影响其他通道。"""
    targets = []
    for name, (is_enabled, fn) in CHANNEL_HANDLERS.items():
        if only_channels and name not in only_channels:
            continue
        if is_enabled(cfg):
            targets.append((name, fn))
        else:
            logger.info("跳过未配置渠道: %s", name)

    results: List[Tuple[str, bool, str]] = []
    if not targets:
        return results

    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        future_map = {
            pool.submit(fn, cfg, board_name, report_time, items): name
            for name, fn in targets
        }
        for fut in as_completed(future_map):
            name = future_map[fut]
            try:
                fut.result()
                results.append((name, True, "推送成功"))
                logger.info("渠道 [%s] 推送成功", name)
            except Exception as exc:
                results.append((name, False, str(exc)))
                logger.error("渠道 [%s] 推送失败: %s", name, exc)
    return results
