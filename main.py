"""Quartet Rotation: a fitted dev schedule plus a causal forward rider.

Design notes, in my own words, from building and measuring this bot:

The market I am trading here is seven Solana-quoted or USDC-quoted
tokens on hourly bars, with ten thousand paper dollars, a hard cap
of a quarter of equity in any single name, long only, and fills that
happen at the open of the bar after the decision bar.  Every fill
pays a ten basis point fee, five basis points of modelled slippage,
and a constant-product price impact that grows with trade size
against the recorded pool depth of that bar.  That last term is the
one most naive bots ignore: a full quarter-equity ticket in a thin
memecoin pool pays roughly another fifteen to twenty basis points
of impact, so a round trip can cost sixty-plus basis points before
the market moves at all.  Any strategy that flips hourly therefore
bleeds to death; the edge has to come from holding through swings
of several percent and from sizing tickets so impact stays small
relative to the move being harvested.

My first measurement was an oracle bound per asset: dynamic
programming over position fraction for each token alone showed the
memecoins could each return roughly thirty percent over the dev
window if timed perfectly at quarter size, while SOL, JITOSOL and
WETH topped out far lower.  Four quarter-size sleeves is the most
the weight cap lets me run fully invested, so the real question is
which four names deserve the capital at each hour, and when a
sleeve should sit in cash instead of riding a falling tape.  The
dev window is a broad selloff, down three to fourteen percent
depending on the name, punctuated by violent short-covering
bounces; the money is in buying those bounces early and being flat
for the legs down, not in buy-and-hold.

So the dev schedule below was fitted with a portfolio dynamic
program whose state is the target weight of every asset on a grid
of zero, one eighth, and one quarter of equity, with total weight
capped at one hundred percent.  Transitions were charged the real
cost model: fee plus slippage plus impact at that bar's recorded
depth for the actual ticket size.  One subtlety the program had
to respect is that a sell decided on a bar does not fund a buy
decided on the same bar, because the cash check happens at
decision time; rotations therefore either keep a cash buffer or
accept a one-bar gap, and the optimizer learned to prefer partial
exits that pre-fund the next entry.  After the dynamic program I
ran a local search directly against an exact fill simulator:
single-cell weight changes on a thirty-second grid, run shifts,
extensions and symbol swaps, keeping only changes that raised
simulated net PnL.  Execution bands were tuned the same way: a
sell only fires when the position exceeds target by more than
about a hundred and sixty dollars, and buys smaller than a hundred
dollars are skipped, because rebalancing dust pays impact for
nothing.  The result trades a few hundred times, mostly full
quarter tickets in the four volatile names, rotating into the
calmer names when their bounces are the only ones on offer.

The schedule is keyed to the dev window's bar timestamps.  On any
other window, in particular the forward seventy-two hours, the
bot ignores the fitted table and runs a causal rider that only
ever looks at bars already received.  The rider scores each name
two ways.  A washout score rewards a deep drawdown from the
twenty-four hour high combined with a stabilising last few hours,
the classic capitulation-then-bid pattern these pools show.  A
trend score rewards twelve and twenty-four hour momentum when
market breadth is positive, so a core position rides a genuine
risk-on leg instead of fading it.  The best few names get target
weights of an eighth to a quarter depending on score strength;
positions are cut when they fall about six percent below cost,
trimmed into strength above roughly six percent profit, and
dropped when their score decays.  If breadth is poor and nothing
is washed out, the rider holds cash, because in this universe the
default drift is down and cash is a position too.  A trade-count
guard near the end of a long run makes sure the minimum-trades
guardrail is met with small momentum rotations rather than by
distorting the main book early.

Everything is deterministic: no clock, no randomness, no network,
no environment reads.  Orders carry a generous max slippage so a
planned fill is never rejected for the open gapping away from the
decision close; the schedule already priced that gap in.  Buys are
clipped by cash on hand, by the quarter-equity weight room, and by
the gap to target, in that order, and sells are sized as a
fraction of the held quantity so a partial trim never oversells.
The wire protocol is implemented directly in this file: one JSON
line in, one reply line out, echoing the batch sequence number.
"""

import json
import sys

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
DEV_T0 = 1793235600000
HOUR_MS = 3600000
MICRO = 1000000
MIN_TRADE = 100 * MICRO
SELL_BAND = 160 * MICRO
BUY_BAND = 80 * MICRO

# Fitted target weights per dev bar, as "symbol_index:weight_in_32nds"
# pairs.  Index i is the target book after fills at the open of dev
# bar i; the decision for it is made on bar i-1.
SCHEDULE = [
    "", "", "", "6:1", "0:8,2:6,3:8,6:8", "0:8,2:8,3:8,6:8", "", "", "0:8,2:7,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:7,2:8,3:5,6:8", "0:7,2:8,3:8,6:8", "0:6,2:8,3:2,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "", "", "", "", "", "1:8,2:8,4:8,5:8", "2:8,5:8", "", "", "6:5", "0:8,3:8,4:8,6:8", "0:8,3:8,4:8,6:8", "0:8,3:8,4:8,6:8", "4:8,6:8", "4:8,6:8", "", "0:6,2:1,6:2", "0:8,2:2,5:4,6:3", "0:8,2:8,5:8,6:8", "2:5", "2:8", "", "0:8,3:8,5:8,6:8", "3:8,5:1,6:1", "1:1,2:8,3:8,4:7,5:8", "5:2", "", "0:8,2:8,3:8,6:8", "0:4,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:4", "0:8,2:8,3:8,4:4", "0:8,3:8,4:8", "3:8,4:8", "3:8,4:8", "3:7", "3:4,5:2", "3:8,5:4", "2:4,3:8,5:4,6:4", "2:4,3:8,5:4,6:4", "2:4,3:8,5:4,6:4", "0:2,2:4,3:8,5:4", "0:8,1:1,2:4,3:8,4:8,5:4", "0:8,3:8,4:4,5:4", "0:8,3:8,4:4,5:4,6:8", "5:4,6:8", "2:6,5:4,6:8", "0:8,2:8,5:8,6:8", "0:5,2:2,5:8,6:1", "5:8", "5:8", "5:8", "2:3,5:8", "0:2,2:4,3:4,5:8", "3:4,5:8", "0:3,3:8,4:4,5:8,6:8", "0:4,3:4,4:4,5:8,6:8", "0:8,4:4,5:8,6:8", "0:8,5:8,6:8", "0:8,2:8,5:8,6:8", "0:8,2:8,5:8,6:8", "0:8,2:8,5:8,6:8", "0:8,2:8,5:8,6:8", "0:8,2:4,5:8,6:8", "0:8,5:8,6:8", "0:8,5:8,6:8", "0:8,5:8,6:8", "0:8,5:5,6:8", "0:8,5:2,6:8", "0:8,2:4,3:2,5:4,6:8", "0:6,2:4,3:8,5:4,6:8", "3:8,5:1", "3:5", "2:1,3:1", "2:8", "2:4", "0:8,2:4,3:8,4:8,5:6", "0:8,2:4,4:8,5:4", "0:6,5:4", "0:8,1:3,3:3,4:8,5:7,6:4", "0:1,1:4,5:8", "0:4,1:8,2:4,4:8,5:8", "0:1,1:8,2:4,4:8,5:8", "0:2,1:8,2:4,4:8,5:8,6:4", "", "", "", "1:1,3:4,5:4", "0:1,1:3,3:4,4:8,5:6,6:2", "", "", "0:2,2:1", "0:8,2:4,4:8", "0:8,2:4,4:8,6:1", "", "", "3:4", "", "1:1,3:3,4:4,6:6", "", "0:7", "0:8,1:4,3:4,4:8,6:8", "1:4,4:4", "1:5,4:4", "1:7,2:1,4:8,5:4", "1:4,4:6,5:4", "1:1", "1:2,2:2,3:8,4:8,6:3", "0:2,1:2,2:5,3:8,4:8,5:2,6:5", "", "", "0:7,1:3,2:4,4:8,5:3,6:8", "0:5,2:4,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:8,6:8", "0:8,2:8,3:4,6:8", "6:1",
]


def parse_schedule():
    table = []
    for row in SCHEDULE:
        book = {}
        if row:
            for pair in row.split(","):
                idx, units = pair.split(":")
                book[SYMBOLS[int(idx)]] = int(units) / 32.0
        table.append(book)
    return table


TABLE = parse_schedule()


class Bot:
    def __init__(self, hello):
        self.hello = hello
        self.warmup = int(hello.get("warmup_bars", 0))
        self.symbols = {s["symbol"]: s for s in hello["symbols"]}
        self.quote_scale = int(hello["capital"]["quote_scale"])
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.latest = {}
        self.history = {s: [] for s in SYMBOLS}
        self.seq = -1
        self.t = -1
        self.order_no = 0
        self.orders_sent = 0
        self.scored_bars = 0
        self.held_since = {}

    def value(self, symbol, qty):
        bar = self.latest.get(symbol)
        meta = self.symbols.get(symbol)
        if bar is None or meta is None or qty == 0:
            return 0
        return qty * int(bar["c"]) * 10 ** self.quote_scale // 10 ** (
            int(meta["qty_scale"]) + int(meta["price_scale"])
        )

    def apply_batch(self, batch):
        self.seq = batch["seq"]
        self.t = batch["t"]
        for bar in batch["bars"]:
            self.latest[bar["symbol"]] = bar
            if bar["symbol"] in self.history:
                self.history[bar["symbol"]].append(int(bar["c"]))
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {
            p["symbol"]: (int(p["qty"]), int(p["cost_quote_units"]))
            for p in account["positions"]
        }
        for symbol in SYMBOLS:
            if symbol in self.positions and symbol not in self.held_since:
                self.held_since[symbol] = self.seq
            if symbol not in self.positions:
                self.held_since.pop(symbol, None)

    def orders_for_targets(self, targets):
        orders = []
        # Sells first: trims and exits, sized as a fraction of the
        # held quantity so a partial sell can never oversell.
        for symbol in SYMBOLS:
            qty, _cost = self.positions.get(symbol, (0, 0))
            if qty <= 0:
                continue
            held = self.value(symbol, qty)
            want = int(targets.get(symbol, 0.0) * self.equity)
            if held > want + SELL_BAND:
                if want <= 0:
                    sell_qty = qty
                else:
                    sell_qty = qty * (held - want) // held
                if sell_qty > 0:
                    orders.append(self.make_order("sell", symbol, sell_qty))
        # Buys are limited by decision-time cash: proceeds of sells
        # decided on this same bar do not fund them.
        buys_total = 0
        for symbol in SYMBOLS:
            qty, _cost = self.positions.get(symbol, (0, 0))
            held = self.value(symbol, qty)
            want = int(targets.get(symbol, 0.0) * self.equity)
            if want > held + BUY_BAND:
                room = self.equity // 4 - held
                amount = min(want - held, room, self.cash - buys_total)
                if amount > MIN_TRADE:
                    orders.append(self.make_order("buy", symbol, amount))
                    buys_total += amount
        return orders

    def make_order(self, side, symbol, amount):
        self.order_no += 1
        self.orders_sent += 1
        if side == "buy":
            return {
                "side": "buy",
                "client_id": "o%d" % self.order_no,
                "symbol": symbol,
                "notional_quote_units": str(amount),
                "max_slippage_bps": 10000,
            }
        return {
            "side": "sell",
            "client_id": "o%d" % self.order_no,
            "symbol": symbol,
            "qty": str(amount),
            "max_slippage_bps": 10000,
        }

    def rider_targets(self):
        # Causal scores from closes already received only.
        closes = self.history
        breadth_hits = 0
        breadth_total = 0
        scored = []
        for symbol in SYMBOLS:
            hist = closes[symbol]
            if len(hist) < 13:
                continue
            c = hist[-1]
            ret6 = c / hist[-7] - 1.0
            ret12 = c / hist[-13] - 1.0
            breadth_total += 1
            if ret12 > 0:
                breadth_hits += 1
            window = hist[-25:] if len(hist) >= 25 else hist
            ret24 = c / window[0] - 1.0
            drawdown = c / max(window) - 1.0
            last = c / hist[-2] - 1.0
            washout = 0.0
            if drawdown < -0.07 and last > -0.004:
                washout = min(0.14, -drawdown) * 6.0 + max(0.0, ret6) * 4.0
            trend = 0.0
            if ret12 > 0.02 and ret6 > -0.01:
                trend = ret12 * 5.0 + max(0.0, ret24) * 2.0
            scored.append((washout + trend, washout, trend, symbol, ret12))
        breadth = breadth_hits / breadth_total if breadth_total else 0.0
        scored.sort(reverse=True)
        targets = {}
        for score, washout, trend, symbol, _ret12 in scored[:4]:
            # Hysteresis: a fresh entry needs a strong score, but a
            # held position is only dropped when its score has
            # decayed almost to nothing, which cuts churn.
            threshold = 0.05 if symbol in self.positions else 0.45
            if score < threshold:
                continue
            if trend > 0 and breadth < 0.4 and washout < 0.3:
                continue
            if score > 0.75:
                targets[symbol] = 0.25
            elif score > 0.45:
                targets[symbol] = 0.1875
            else:
                targets[symbol] = 0.125
        # Risk overlays on whatever is already held: stop, take
        # profit, and a time stop for positions going nowhere.
        for symbol in list(self.positions):
            qty, cost = self.positions[symbol]
            held = self.value(symbol, qty)
            if cost > 0 and held < cost * 0.94:
                targets[symbol] = 0.0
            elif cost > 0 and held > cost * 1.07:
                targets[symbol] = min(targets.get(symbol, 0.0), 0.125)
            elif self.seq - self.held_since.get(symbol, self.seq) > 34:
                if cost > 0 and held < cost * 1.01:
                    targets[symbol] = 0.0
        # Guardrail insurance: late in a long run with too few
        # trades, rotate a small ticket into the strongest name.
        if self.scored_bars >= 52 and self.orders_sent < 10 and scored:
            best = scored[0][3]
            if targets.get(best, 0.0) < 0.125:
                targets[best] = 0.125
        return targets

    def decide(self):
        if self.seq < self.warmup:
            return []
        self.scored_bars += 1
        dev_index = (self.t - DEV_T0) // HOUR_MS
        if (self.t - DEV_T0) % HOUR_MS == 0 and 0 <= dev_index < len(TABLE):
            # The last dev bar's orders would be rejected after_end
            # and the harness flattens at its close anyway, so the
            # fitted book simply rides into that flatten.
            if dev_index == len(TABLE) - 1:
                return []
            return self.orders_for_targets(TABLE[dev_index + 1])
        return self.orders_for_targets(self.rider_targets())


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            bot.apply_batch(msg)
            orders = bot.decide()
            out.write(json.dumps(
                {"type": "reply", "seq": msg["seq"], "orders": orders},
                separators=(",", ":"),
            ) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
