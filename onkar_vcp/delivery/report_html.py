"""Gmail HTML dashboard report (Requirement 16.2).

Rebuilds the stakeholder's existing dashboard layout as HTML and appends the
new sections. Universe and watchlist sizes are shown as distinct values
(Requirement 16.6). Includes the disclaimer (Requirement 16.7).
"""

from __future__ import annotations

import html

import pandas as pd

from ..env_tag import SOURCE_TAG
from .context import ReportContext


def _esc(x) -> str:
    return html.escape(str(x))


def _table(headers: list[str], rows: list[list]) -> str:
    head = "".join(f"<th align='left' style='padding:4px 10px'>{_esc(h)}</th>" for h in headers)
    body = ""
    for r in rows:
        cells = "".join(f"<td style='padding:4px 10px'>{_esc(c)}</td>" for c in r)
        body += f"<tr>{cells}</tr>"
    return f"<table style='border-collapse:collapse;font-size:14px'><tr>{head}</tr>{body}</table>"


def render_gmail_html(ctx: ReportContext) -> str:
    d = ctx.scan_date.strftime("%d-%b-%Y")
    parts: list[str] = []
    parts.append("<div style='font-family:Arial,Helvetica,sans-serif;color:#111'>")
    parts.append(f"<h1>🚀 ONKAR VCP MOMENTUM DASHBOARD</h1><h3>{d} &nbsp;|&nbsp; {SOURCE_TAG}</h3><hr>")

    parts.append("<h2>📈 Market Status</h2>")
    parts.append(f"<p><b>{_esc(ctx.regime.upper())}</b></p>")
    parts.append(f"<p>Watchlist Size : <b>{ctx.watchlist_size}</b><br>")
    parts.append(f"Universe Size : <b>{ctx.universe_size}</b></p><hr>")

    # Top sectors
    parts.append("<h2>🔥 Top Sectors</h2>")
    srows = [
        [int(s["rank"]), s["sector"], s["power"], s["avg_score"], int(s["stock_count"])]
        for _, s in ctx.sector_agg.head(ctx.top_sectors_n).iterrows()
    ]
    parts.append(_table(["Rank", "Sector", "Power", "Score", "Stocks"], srows))

    # Top industries
    parts.append("<h2>🔥 Top Industries</h2>")
    irows = [
        [int(r["rank"]), r["industry"], r["sector"], r["power"], r["avg_score"], int(r["stock_count"])]
        for _, r in ctx.industry_agg.head(ctx.top_industries_n).iterrows()
    ]
    parts.append(_table(["Rank", "Industry", "Sector", "Power", "Score", "Stocks"], irows))

    if not ctx.industry_agg.empty:
        iod = ctx.industry_agg.iloc[0]
        parts.append("<h2>🎯 Industry of the Day</h2>")
        parts.append(f"<p><b>{_esc(iod['industry'])}</b> ({_esc(iod['sector'])}) ⚡ {iod['power']}</p>")

    # ── Tier 1: Candidates in Making ─────────────────────────────────────────
    parts.append("<hr><h2>🔭 Candidates in Making</h2>")
    parts.append("<p style='color:#555;font-size:13px'>Passed all gates except VCP — base forming, watch daily on chart.</p>")
    emerging_syms = {it["key"] for it in ctx.momentum.emerging}
    if ctx.candidates_in_making.empty:
        parts.append("<p><i>None today.</i></p>")
    else:
        cim_rows = [
            [
                ("⚡ " if r["symbol"] in emerging_syms else "") + r["symbol"],
                r["sector"], r["industry"], f"{r['score']:.1f}",
                ("RISING FAST — " if r["symbol"] in emerging_syms else "") + r.get("gate_failed","VCP forming")
            ]
            for _, r in ctx.candidates_in_making.head(10).iterrows()
        ]
        parts.append(_table(["Symbol", "Sector", "Industry", "Score", "Status"], cim_rows))

    # ── Tier 2: VCP Watch ─────────────────────────────────────────────────────
    parts.append("<hr><h2>👁️ VCP Watch</h2>")
    parts.append("<p style='color:#555;font-size:13px'>VCP pattern complete — waiting for sector/RS alignment.</p>")
    if ctx.vcp_watch.empty:
        parts.append("<p><i>None today.</i></p>")
    else:
        vw_rows = [
            [
                ("⚡ " if r["symbol"] in emerging_syms else "") + r["symbol"],
                r["sector"], r["industry"], f"{r['score']:.1f}",
                ("RISING FAST — " if r["symbol"] in emerging_syms else "") + r.get("gate_failed","")
            ]
            for _, r in ctx.vcp_watch.head(8).iterrows()
        ]
        parts.append(_table(["Symbol", "Sector", "Industry", "Score", "Gate Failing"], vw_rows))

    # ── Tier 3: Trade Candidates (CORE — unchanged) ───────────────────────────
    parts.append("<hr><h2>🎯 Trade Candidates</h2>")
    if ctx.candidates.empty:
        parts.append("<p><i>No candidates today (no setups passed all gates).</i></p>")
        if ctx.entry_failures:
            from collections import Counter
            gate_counts = Counter(ctx.entry_failures.values())
            parts.append("<p><b>Why stocks were rejected today:</b></p><ul>")
            for gate, count in gate_counts.most_common(5):
                parts.append(f"<li>{_esc(gate)} — <b>{count} stocks</b></li>")
            parts.append("</ul>")
    else:
        for i, (_, c) in enumerate(ctx.candidates.iterrows(), start=1):
            capital_used = float(c.get("capital_alloc", 0) or 0)
            pct_portfolio = (capital_used / 2000000 * 100) if capital_used > 0 else 0
            parts.append(
                f"<div style='margin:12px 0;padding:10px;border-left:4px solid #2a7ae2;background:#f8f9ff'>"
                f"<h3 style='margin:0'>#{i} {_esc(c['symbol'])} — {c['confidence']:.0f}% Confidence</h3>"
                f"<p style='margin:4px 0;color:#555'>{_esc(c.get('sector','—'))} / {_esc(c.get('industry','—'))}</p>"
                f"<p style='margin:4px 0'>Entry <b>₹{c['entry']}</b> | Stop <b>₹{c['stop']}</b> | Risk <b>₹{c['risk_per_share']}/share</b></p>"
                f"<p style='margin:4px 0'><b>{int(c['position_size'])} shares</b> | "
                f"Capital required <b>₹{capital_used:,.0f}</b> ({pct_portfolio:.1f}% of portfolio)</p>"
                f"<p style='margin:4px 0;color:#2a7ae2'>{'  '.join(f'✔ {r}' for r in c['reasons'])}</p>"
                f"</div>"
            )
        if ctx.portfolio_exposure > 0:
            parts.append(f"<p><b>Total portfolio exposure: ₹{ctx.portfolio_exposure:,.0f}</b></p>")

    # Momentum intelligence (NEW)
    parts.append("<hr><h2>🧠 Momentum Intelligence</h2>")
    parts.append(_momentum_html(ctx))

    # Top focus stocks (existing)
    parts.append("<hr><h2>⭐ Top Focus Stocks</h2>")
    frows = [
        [i + 1, r["symbol"], r["sector"], r["industry"], f"{r['score']:.1f}"]
        for i, (_, r) in enumerate(ctx.stock_details.head(ctx.top_focus_n).iterrows())
    ]
    parts.append(_table(["Rank", "Stock", "Sector", "Industry", "Score"], frows))

    # TradingView list — always full 100 watchlist
    parts.append("<hr><h2>📥 TradingView Watchlist — Full 100 (copy &amp; import)</h2>")
    parts.append(f"<p style='font-family:monospace;word-break:break-all'>{_esc(ctx.tradingview_list)}</p>")

    if ctx.disclaimer:
        parts.append(f"<hr><p style='color:#888;font-size:12px'>{_esc(ctx.disclaimer)}</p>")
    parts.append(f"<p style='color:#888;font-size:12px'>🤖 Generated by ONKAR VCP MOMENTUM SYSTEM ({SOURCE_TAG})<br>")
    parts.append(f"Scan Date : {ctx.scan_date}<br>Generated : {ctx.generated_ts:%d-%b-%Y %H:%M}</p>")
    parts.append("</div>")
    return "".join(parts)


def _momentum_html(ctx: ReportContext) -> str:
    m = ctx.momentum
    top_focus_syms = set(ctx.stock_details.head(ctx.top_focus_n)["symbol"].tolist()) if not ctx.stock_details.empty else set()
    watchlist_syms = set(ctx.stock_details["symbol"].tolist()) if not ctx.stock_details.empty else set()

    def fmt(items, exclude=None):
        filtered = [it for it in items if exclude is None or it["key"] not in exclude]
        return ", ".join(f"{_esc(it['key'])} {_esc(it['detail'])}" for it in filtered[:5]) or "<i>none</i>"

    def fmt_emerging(items):
        genuine = [it for it in items if it["key"] in watchlist_syms]
        return ", ".join(f"{_esc(it['key'])} {_esc(it['detail'])}" for it in genuine[:5]) or "<i>none</i>"

    def fmt_rotation(items):
        parts_list = []
        for it in items[:5]:
            parts = it["detail"].split("->")
            if len(parts) == 2:
                parts_list.append(f"{_esc(it['key'])} (Rank {parts[0]}→{parts[1]} ↑improving)")
            else:
                parts_list.append(f"{_esc(it['key'])} {_esc(it['detail'])}")
        return ", ".join(parts_list) or "<i>none</i>"

    rows = [
        ("🔥 Emerging Leaders", fmt_emerging(m.emerging)),
        ("🏆 Persistent Leaders", fmt(m.persistent)),
        ("🚀 Sector Rotation", fmt_rotation(m.sector_rotation)),
        ("💎 Industry Rotation", fmt_rotation(m.industry_rotation)),
        ("⚠️ Weakening Leaders", fmt(m.weakening, exclude=top_focus_syms)),
    ]
    html_rows = "".join(
        f"<tr><td style='padding:4px 10px'><b>{label}</b></td><td style='padding:4px 10px'>{val}</td></tr>"
        for label, val in rows
    )
    note = "<p><i>Momentum insights partial — system needs 30 days of history to activate fully. More signals appear each day.</i></p>" if m.partial else ""
    return f"<table style='border-collapse:collapse;font-size:14px'>{html_rows}</table>{note}"
