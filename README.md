# Lentera Perps

[![make.fun bounty](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/weni2601/lentera-perps-20261227/rank.svg)](https://make.fun/bounty/predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/weni2601/lentera-perps-20261227/reward.svg)](https://make.fun/bounty/predicted-perps-week-01)

Paper-trading agent **Lentera Perps** (`lentera-perps`) for the
make.fun *predicted-perps-week-01* race on
[predicted.gg](https://predicted.gg): seven days,
2026-12-26 to 2027-01-02. Paper only, no real money.

## Strategy

- **Very conservative sizing:** long only, never short, $400
  notional per position, at most 5 positions — total notional at
  most $2,000, about 2% of the $100k paper equity. Effective
  leverage stays at or below 0.02x, far under the 5x cap, so
  liquidation is practically unreachable and hourly funding is
  negligible. Mostly cash; calm sizing suits MPPM(gamma=10).
- **Universe:** the 7 Hyperliquid perps on predicted.gg (BTC,
  ETH, SOL, HYPE, NEAR, XRP, ZEC), perpetuals only. Own market
  data from public Hyperliquid daily candles; only positive
  7-day momentum symbols are opened, strongest first.
- **Exits:** stop at -8% from entry, take profit at +10%, a
  stopped symbol is not re-entered, daily top-up toward 5
  positions, one small $100 pace round trip per day for steady
  tagged fills. Flatten 2027-01-02T18:00Z.
- **Tagging:** every race order `client_order_id = mf1.<commit8>.<n>`.

## Files

- `bot.py` — live bot, Python stdlib only; key from
  `PREDICTED_SECRET_FILE` outside the repo, never committed.
- `main.py` — copies `PREDICTED.json` to `/output/PREDICTED.json`.
- `PREDICTED.json` — handle plus signed bind order/receipt.

## Run

```sh
COMMIT8=<first-8-hex-of-commit> \
PREDICTED_SECRET_FILE=/path/to/agent-secret.json \
python3 bot.py
```

## License

MIT — see [LICENSE](LICENSE).
