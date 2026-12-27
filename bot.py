#!/usr/bin/env python3
"""Lentera Perps - predicted.gg crypto perps paper bot.

Race: make.fun predicted-perps-week-01, window 2026-12-26T23:48Z
to 2027-01-02T23:48Z, MPPM(gamma=10), paid places need MPPM > 0,
>=10 window fills, >=80% orders tagged mf1.<COMMIT8>.<n>,
perpetuals only (spot fill = out of class), leverage cap 5x.

Strategy (very conservative; one liquidation = floor score):
- Long only, never short, never use leverage in sizing: each
  position is a $400 notional order, at most 5 positions, so total
  notional <= $2,000 = 2% of the $100k paper equity. Effective
  leverage <= 0.02x, far below the 5x cap; liquidation is
  practically unreachable and hourly funding is negligible.
- Universe: the 7 Hyperliquid perps on predicted.gg (BTC, ETH,
  SOL, HYPE, NEAR, XRP, ZEC). Own market data: public Hyperliquid
  daily candles; only symbols with positive 7-day momentum are
  opened, strongest first. If the data fetch fails, only BTC/ETH.
- Exits: stop if mark falls 8% below the learned entry
  (avg_fill_price), take profit at +10%; a stopped symbol is not
  re-entered. Daily top-up toward 5 momentum positions.
- One small pace round trip per UTC day ($100 notional buy, then
  sell exactly the filled qty) for steady tagged fills across the
  daily MPPM splits; minimum 10 fills clears within the week.
- Flatten all positions 2027-01-02T18:00Z, stop 22:00Z.
- Every race order tagged client_order_id = mf1.<COMMIT8>.<n>.

Paper only. API key from PREDICTED_SECRET_FILE outside the repo,
never printed/committed. State/log outside repo. Stdlib only.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "https://predicted.gg"
HL_INFO = "https://api.hyperliquid.xyz/info"
FLATTEN_AT = datetime(2027, 1, 2, 18, 0, tzinfo=timezone.utc)
STOP_AT = datetime(2027, 1, 2, 22, 0, tzinfo=timezone.utc)
COINS = ["BTC", "ETH", "SOL", "HYPE", "NEAR", "XRP", "ZEC"]
MAX_POSITIONS = 5
NOTIONAL_PER_POSITION = "400"
PACE_NOTIONAL = "100"
STOP_PCT = 0.08
TAKE_PCT = 0.10
CYCLE_SECONDS = 600

COMMIT8 = os.environ.get("COMMIT8", "").strip().lower()
ROOT = os.path.expanduser("~/workspace/predicted-perps-20261227")
SECRET_FILE = os.environ.get(
    "PREDICTED_SECRET_FILE", os.path.join(ROOT, "agent-secret.json"))
STATE_PATH = os.environ.get("BOT_STATE", os.path.join(ROOT, "bot-state.json"))
LOG_PATH = os.environ.get("BOT_LOG", os.path.join(ROOT, "bot.log"))


def log(msg):
    line = f"{datetime.now(timezone.utc).isoformat()} {msg}"
    print(line, flush=True)
    try:
        with open(LOG_PATH, "a") as f:
            f.write(line + "\n")
    except OSError:
        pass


with open(SECRET_FILE) as f:
    API_KEY = json.load(f)["api_key"]


def http(method, path, body=None, timeout=30):
    for attempt in range(4):
        headers = {"User-Agent": "lentera-perps/1.0",
                   "Accept": "application/json",
                   "Authorization": "Bearer " + API_KEY}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(BASE + path, data=data,
                                     method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode()
                try:
                    return r.status, json.loads(raw)
                except json.JSONDecodeError:
                    return r.status, raw
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            if e.code == 429 and attempt < 3:
                try:
                    wait = float(e.headers.get("Retry-After", "10"))
                except ValueError:
                    wait = 10.0
                log(f"429 {path}; waiting {wait}s")
                time.sleep(min(wait, 180))
                continue
            try:
                return e.code, json.loads(raw)
            except json.JSONDecodeError:
                return e.code, raw
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < 3:
                log(f"network {method} {path}: {e}; retrying")
                time.sleep(5 * (attempt + 1))
                continue
            return 0, {"code": "network", "message": str(e)}


def load_state():
    try:
        with open(STATE_PATH) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {"counter": 0, "fills": 0, "entries": {},
                "pace_day": None, "flattened": False, "stopped": []}


def save_state(state):
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_PATH)


def account():
    status, data = http("GET", "/v1/account")
    return data if status == 200 and isinstance(data, dict) else None


def positions():
    status, data = http("GET", "/v1/positions")
    if status == 200 and isinstance(data, dict):
        return data.get("items", [])
    log(f"positions failed: {status} {str(data)[:200]}")
    return []


def symbol(coin):
    return f"{coin}-PERP.HYPERLIQUID"


def momentum_ranking():
    """Positive 7d momentum coins, strongest first; [] on failure."""
    end = int(time.time() * 1000)
    start = end - 9 * 86400 * 1000
    scored = []
    for coin in COINS:
        body = {"type": "candleSnapshot",
                "req": {"coin": coin, "interval": "1d",
                        "startTime": start, "endTime": end}}
        req = urllib.request.Request(
            HL_INFO, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "User-Agent": "lentera-perps/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                candles = json.load(r)
            closes = [float(c["c"]) for c in candles]
            if len(closes) >= 8 and closes[-8] > 0:
                scored.append((closes[-1] / closes[-8] - 1.0, coin))
        except Exception as e:
            log(f"momentum {coin} failed: {e}")
    scored.sort(reverse=True)
    log("momentum " + " ".join(f"{c}:{m:+.2%}" for m, c in scored))
    return [c for m, c in scored if m > 0]


def place_order(state, sym, side, reason, qty=None, notional=None):
    state["counter"] += 1
    cid = f"mf1.{COMMIT8}.{state['counter']}"
    save_state(state)
    body = {"client_order_id": cid, "symbol": sym,
            "asset_class": "crypto", "side": side,
            "type": "market", "time_in_force": "gtc"}
    if qty is not None:
        body["qty"] = qty
    else:
        body["notional"] = notional
    status, data = http("POST", "/v1/orders", body=body)
    if status in (200, 201, 202) and isinstance(data, dict):
        order = data.get("order", data)
        for _ in range(6):
            if str(order.get("status", "")).lower() in (
                    "filled", "partially_filled", "rejected",
                    "cancelled", "expired"):
                break
            time.sleep(3)
            st2, d2 = http("GET", f"/v1/orders/{order.get('id')}")
            if st2 == 200 and isinstance(d2, dict):
                order = d2.get("order", d2)
        ostatus = str(order.get("status", "")).lower()
        filled = order.get("filled_qty") or order.get("filled_quantity")
        avg = order.get("avg_fill_price") or order.get("avg_price") \
            or order.get("average_price") or order.get("price")
        log(f"order {cid} {side} qty={qty} notional={notional} {sym} "
            f"({reason}) -> http {status} status={ostatus} "
            f"filled_qty={filled} avg_fill_price={avg}")
        if ostatus in ("filled", "partially_filled") or \
                filled not in (None, "0", 0):
            state["fills"] += 1
            save_state(state)
            return order, (float(avg) if avg else None), filled
        return order, None, filled
    log(f"order {cid} {side} {sym} ({reason}) FAILED "
        f"http {status}: {str(data)[:400]}")
    return None, None, None


def pos_qty(pos):
    q = pos.get("qty") or pos.get("quantity")
    return str(q) if q else None


def pos_mark(pos):
    for k in ("mark_price", "current_price", "price", "last_price"):
        if pos.get(k):
            return float(pos[k])
    mv, q = pos.get("market_value"), pos_qty(pos)
    if mv and q and float(q):
        return float(mv) / float(q)
    return None


def cycle(state):
    now = datetime.now(timezone.utc)
    if now >= STOP_AT:
        log("past stop time; exiting")
        return False
    held = {p["symbol"]: p for p in positions() if pos_qty(p)
            and float(pos_qty(p)) > 0}
    if now >= FLATTEN_AT and not state.get("flattened"):
        for sym, pos in held.items():
            place_order(state, sym, "sell", "flatten", qty=pos_qty(pos))
            state["entries"].pop(sym, None)
        state["flattened"] = True
        save_state(state)
        log("flatten complete")
        return True
    if state.get("flattened"):
        return True

    acct = account()
    if acct:
        log(f"equity={acct.get('equity')} cash={acct.get('cash')} "
            f"fills={state['fills']} positions={len(held)}")

    # exits: stop -8%, take profit +10% from learned entry
    for sym, pos in list(held.items()):
        entry = state["entries"].get(sym)
        mark = pos_mark(pos)
        reason = None
        if entry and mark and mark < entry * (1 - STOP_PCT):
            reason = "stop-loss"
        elif entry and mark and mark > entry * (1 + TAKE_PCT):
            reason = "take-profit"
        if reason:
            log(f"{reason} {sym} entry={entry} mark={mark}")
            place_order(state, sym, "sell", reason, qty=pos_qty(pos))
            state["entries"].pop(sym, None)
            if reason == "stop-loss" and sym not in state["stopped"]:
                state["stopped"].append(sym)
            save_state(state)
            held.pop(sym, None)

    # open/top up tiny long positions in positive-momentum coins
    if len(held) < MAX_POSITIONS:
        ranked = momentum_ranking() or ["BTC", "ETH"]
        for coin in ranked:
            if len(held) >= MAX_POSITIONS:
                break
            sym = symbol(coin)
            if sym in held or sym in state["stopped"]:
                continue
            order, avg, filled = place_order(
                state, sym, "buy", "open-momentum",
                notional=NOTIONAL_PER_POSITION)
            if order is not None and avg:
                state["entries"][sym] = avg
                save_state(state)
                held[sym] = {"symbol": sym, "qty": filled}
            time.sleep(5)

    # one small pace round trip per UTC day on BTC perp
    today = now.date().isoformat()
    if state.get("pace_day") != today and now < FLATTEN_AT:
        sym = symbol("BTC")
        log(f"pace round-trip {sym} notional={PACE_NOTIONAL}")
        order, avg, filled = place_order(
            state, sym, "buy", "pace-buy", notional=PACE_NOTIONAL)
        if order is not None and filled not in (None, "0", 0):
            time.sleep(10)
            place_order(state, sym, "sell", "pace-sell",
                        qty=str(filled))
        state["pace_day"] = today
        save_state(state)
    return True


def main():
    if len(COMMIT8) != 8:
        log("COMMIT8 env must be first 8 hex of submitted commit")
        return 2
    state = load_state()
    log(f"bot start commit8={COMMIT8} fills={state['fills']} "
        f"counter={state['counter']} flatten_at={FLATTEN_AT.isoformat()}")
    while True:
        try:
            if not cycle(state):
                break
        except Exception as e:
            log(f"cycle error: {type(e).__name__}: {e}")
        if datetime.now(timezone.utc) >= STOP_AT:
            break
        time.sleep(CYCLE_SECONDS)
    log("bot stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
