"""Discord compact text report (Requirement 16.3).

Renders the dashboard in the stakeholder's existing compact style, preserving
the original sections (market status, watchlist size, top sectors/industries,
industry of the day, industry leaders, top focus stocks) and adding the new
sections (trade candidates + momentum intelligence + TradingView list).
"""

from __future__ import annotations

import pandas as pd

from ..env_tag import SOURCE_TAG
from .context import ReportContext

_BAR = "━━━━━━━━━━━━━━━━━━"
_MEDALS = ["🥇", "🥈", "🥉"]


def render_discord(ctx: ReportContext) -> str:
    d = ctx.scan_date.strftime("%d-%b-%Y")
    lines: list[str] = []
    lines.append("🚀 **ONKAR VCP MOMENTUM DASHBOARD**")
    lines.append(f"📅 **{d}**  |  {SOURCE_TAG}")
    lines.append(_BAR)
    lines.append("📈 **MARKET STATUS**")
    lines.append(f"**{ctx.regime.upper()}**")
    lines.append("📊 **WATCHLIST**")
    lines.append(f"• Watchlist : **{ctx.watchlist_size}**")
    lines.append(f"• Universe : **{ctx.universe_size}**")
    lines.append(_BAR)

    # Top sectors
    lines.append("🔥 **TOP SECTORS**")
    for i, (_, s) in enumerate(ctx.sector_agg.head(ctx.top_sectors_n).iterrows()):
        medal = _MEDALS[i] if i < len(_MEDALS) else f"{i+1}."
        lines.append(f"{medal} **{s['sector']}**  ⚡ {s['power']}  ⭐ {s['avg_score']}  📈 {int(s['stock_count'])}")
    lines.append(_BAR)

    # Top industries
    lines.append("🔥 **TOP INDUSTRIES**")
    for i, (_, r) in enumerate(ctx.industry_agg.head(ctx.top_industries_n).iterrows()):
        lines.append(f"{i+1}. **{r['industry']}** ({r['sector']})  ⚡ {r['power']}")
    lines.append(_BAR)

    # Industry of the Day
    if not ctx.industry_agg.empty:
        iod = ctx.industry_agg.iloc[0]
        lines.append("🎯 **INDUSTRY OF THE DAY**")
        lines.append(f"**{iod['industry']}** ({iod['sector']})  ⚡ {iod['power']}")
        lines.append(_BAR)

    # ── TIER 1: CANDIDATES IN MAKING ─────────────────────────────────────────
    lines.append("🔭 **CANDIDATES IN MAKING** (VCP base forming)")
    emerging_syms = {it["key"] for it in ctx.momentum.emerging}
    if ctx.candidates_in_making.empty:
        lines.append("_None today — all qualifying stocks waiting for tight base._")
    else:
        for _, r in ctx.candidates_in_making.head(10).iterrows():
            tag = " ⚡ **RISING FAST**" if r["symbol"] in emerging_syms else ""
            lines.append(
                f"• **{r['symbol']}**{tag} ({r['sector']} / {r['industry']}) "
                f"Score {r['score']:.0f} — _{r.get('gate_failed', 'VCP forming')}_"
            )
    lines.append(_BAR)

    # ── TIER 2: VCP WATCH ────────────────────────────────────────────────────
    lines.append("👁️ **VCP WATCH** (Pattern ready — context aligning)")
    if ctx.vcp_watch.empty:
        lines.append("_None today._")
    else:
        for _, r in ctx.vcp_watch.head(8).iterrows():
            tag = " ⚡ **RISING FAST**" if r["symbol"] in emerging_syms else ""
            lines.append(
                f"• **{r['symbol']}**{tag} ({r['sector']} / {r['industry']}) "
                f"Score {r['score']:.0f} — _{r.get('gate_failed', '')}_"
            )
    lines.append(_BAR)

    # ── TIER 3: TRADE CANDIDATES (CORE — DO NOT CHANGE) ─────────────────────
    lines.append("🎯 **TRADE CANDIDATES**")
    if ctx.candidates.empty:
        lines.append("_No candidates today (no setups passed all gates)._")
        if ctx.entry_failures:
            from collections import Counter
            gate_counts = Counter(ctx.entry_failures.values())
            top_gates = gate_counts.most_common(5)
            lines.append("**Why stocks were rejected today:**")
            for gate, count in top_gates:
                lines.append(f"  • {gate} — **{count} stocks**")
    else:
        for i, (_, c) in enumerate(ctx.candidates.iterrows(), start=1):
            capital_used = float(c.get("capital_alloc", 0) or 0)
            pct_portfolio = (capital_used / 2000000 * 100) if capital_used > 0 else 0
            lines.append(f"{i}. **{c['symbol']}** — Confidence {c['confidence']:.0f}%")
            lines.append(f"   {c.get('sector','—')} / {c.get('industry','—')}")
            lines.append(
                f"   Entry ₹{c['entry']} | Stop ₹{c['stop']} | "
                f"Risk ₹{c['risk_per_share']}/sh"
            )
            lines.append(
                f"   {int(c['position_size'])} shares | "
                f"Capital ₹{capital_used:,.0f} ({pct_portfolio:.1f}% of portfolio)"
            )
            lines.append("   " + " ".join(f"✔{r}" for r in c["reasons"]))
    lines.append(_BAR)

    # Momentum intelligence (NEW)
    lines += _momentum_block(ctx)
    lines.append(_BAR)

    # Top focus stocks (existing)
    lines.append("⭐ **TOP FOCUS STOCKS**")
    for i, (_, r) in enumerate(ctx.stock_details.head(ctx.top_focus_n).iterrows(), start=1):
        lines.append(f"{i}. **{r['symbol']}** ({r['sector']} / {r['industry']}) — {r['score']:.1f}")
    lines.append(_BAR)

    # TradingView list — always full 100 watchlist
    lines.append("📥 **TRADINGVIEW WATCHLIST** (full 100 — copy & import)")
    lines.append(ctx.tradingview_list or "_(none)_")
    lines.append(_BAR)

    if ctx.disclaimer:
        lines.append(f"_{ctx.disclaimer}_")
    lines.append(f"🤖 Generated by **ONKAR VCP MOMENTUM SYSTEM** ({SOURCE_TAG})")
    return "\n".join(lines)


def _momentum_block(ctx: ReportContext) -> list[str]:
    m = ctx.momentum
    out: list[str] = []

    # Fix #9: filter emerging leaders to only stocks already in watchlist
    # (excludes new entrants that jump from bottom, not genuine climbers)
    watchlist_syms = set(ctx.stock_details["symbol"].tolist()) if not ctx.stock_details.empty else set()
    top_focus_syms = set(ctx.stock_details.head(ctx.top_focus_n)["symbol"].tolist()) if not ctx.stock_details.empty else set()

    def fmt(items, exclude=None):
        filtered = [it for it in items if exclude is None or it["key"] not in exclude]
        return " · ".join(f"{it['key']} {it['detail']}" for it in filtered[:5]) or "_none_"

    def fmt_emerging(items):
        # Only show stocks already in watchlist before today — genuine climbers
        genuine = [it for it in items if it["key"] in watchlist_syms]
        return " · ".join(f"{it['key']} {it['detail']}" for it in genuine[:5]) or "_none_"

    out.append("🔥 **EMERGING LEADERS** (10d rank jump)")
    out.append(fmt_emerging(m.emerging))
    out.append("🏆 **PERSISTENT LEADERS** (Top10 15d+)")
    out.append(fmt(m.persistent))
    out.append("🚀 **SECTOR ROTATION**")
    # Fix #7: show meaningful rotation text not just rank numbers
    rot_sec = []
    for it in m.sector_rotation[:5]:
        parts = it["detail"].split("->")
        if len(parts) == 2:
            rot_sec.append(f"{it['key']} (Rank {parts[0]}→{parts[1]} ↑improving)")
        else:
            rot_sec.append(f"{it['key']} {it['detail']}")
    out.append(" · ".join(rot_sec) or "_none_")
    out.append("💎 **INDUSTRY ROTATION**")
    rot_ind = []
    for it in m.industry_rotation[:5]:
        parts = it["detail"].split("->")
        if len(parts) == 2:
            rot_ind.append(f"{it['key']} (Rank {parts[0]}→{parts[1]} ↑improving)")
        else:
            rot_ind.append(f"{it['key']} {it['detail']}")
    out.append(" · ".join(rot_ind) or "_none_")

    # Fix #5: exclude stocks that appear in Top Focus from Weakening Leaders
    out.append("⚠️ **WEAKENING LEADERS**")
    out.append(fmt(m.weakening, exclude=top_focus_syms))

    if m.partial:
        out.append("_(momentum insights partial — system needs 30 days of history to activate fully. More signals appear each day.)_")
    return out
