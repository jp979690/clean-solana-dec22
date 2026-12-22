#!/usr/bin/env python3
"""Clean hourly Solana paper bot, 22 Dec edition.

hello, batch, orders, bar. Slow gates, two names, a cash
buffer, and a stop that never waits for the review bar.
"""
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(
    os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

WINDOW_A, WINDOW_B = 18, 72
CADENCE, CAP_NAMES = 6, 2
FLOOR, HURDLE, LEAP = 0.93, 0.010, 0.08
# Compact rewrite: slow windows stay, the plumbing shrank.
series_by, picks, buy_next = {}, [], False


def grade(closes):
    if len(closes) <= WINDOW_B:
        return None
    recent = closes[-1] / closes[-1 - WINDOW_A] - 1
    trend = closes[-1] / closes[-1 - WINDOW_B] - 1
    if recent < HURDLE or trend <= 0:
        return None
    steps = [b / a - 1 for a, b in
             zip(closes[-WINDOW_A:], closes[-WINDOW_A + 1:])]
    if not steps or max(abs(s) for s in steps) > LEAP:
        return None
    spread = statistics.pstdev(steps) if len(steps) > 1 else 1e-3
    return (recent + trend / 4) / max(spread, 1e-3)


def tick(state, batch):
    global picks, buy_next
    for bar in batch.get("bars", []):
        if bar.get("c"):
            series_by.setdefault(bar["symbol"], []).append(
                float(bar["c"]))
    if state.warming_up:
        return []
    orders, stopped = [], set()
    for sym, pos in list(state.positions.items()):
        mark = state.close(sym)
        if mark and pos.qty > 0 and \
                state.value(sym, pos.qty, mark) < FLOOR * pos.cost:
            orders.append({"side": "sell", "symbol": sym,
                           "qty": pos.qty, "max_slippage_bps": 250})
            stopped.add(sym)
    if buy_next:
        buy_next = False
        slots = CAP_NAMES - len([s for s in state.positions
                                 if s not in stopped])
        todo = [s for s in picks
                if s not in state.positions and s not in stopped]
        for sym in todo[:slots]:
            spend = min(state.cash // (len(todo[:slots]) + 1),
                        state.weight_room(sym))
            if spend >= 1_000_000:
                orders.append({"side": "buy", "symbol": sym,
                               "notional_quote_units": spend,
                               "max_slippage_bps": 250})
        return orders
    if state.seq % CADENCE:
        return orders
    board = sorted(((grade(v), k) for k, v in series_by.items()
                    if grade(v) is not None), reverse=True)
    picks = [k for _, k in board[:CAP_NAMES]]
    for sym, pos in list(state.positions.items()):
        if sym not in picks and sym not in stopped:
            orders.append({"side": "sell", "symbol": sym,
                           "qty": pos.qty, "max_slippage_bps": 250})
    buy_next = True
    return orders


if __name__ == "__main__":
    makefun_bars.run(tick)
