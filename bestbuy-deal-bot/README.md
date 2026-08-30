# Best Buy deal bot

A small cloud-resident service that watches Best Buy prices, pings your phone the
moment something you want is *genuinely* discounted, and — only after you tap
Approve — drives a real browser through checkout.

```
  Best Buy Developer API
          │  every ~3 min
          ▼
   ┌─────────────┐   logs every observation
   │   watcher   │──────────────────────────▶ SQLite price history
   └──────┬──────┘
          │  scoring: median / percentile / target
          ▼
   ┌─────────────┐   signed, single-use, 15-min token
   │  notifier   │──────────────────────────▶ Telegram or ntfy → your phone
   └─────────────┘                                   │
                                                     │ you tap "Buy at $949"
                                                     ▼
   ┌─────────────┐   re-checks the live total, then  ┌──────────┐
   │   /approve  │──────────────────────────────────▶│ Playwright│──▶ order
   └─────────────┘                                    └──────────┘
```

## The part that makes it useful

Most price-alert bots fire on `regularPrice - salePrice`. That number belongs to
the retailer, and on gaming laptops it is close to fiction — a machine that has
sold for $1,199 every day of its life will still carry a "was $1,499, now 20%
off!" tag forever. A bot built on that wakes you up daily and teaches you to
ignore it.

So `dealscore.py` decides using prices *we watched happen*:

| Rule | Fires when | Guards against |
|---|---|---|
| Target price | price ≤ your number | — (you asked for it) |
| Median discount | ≥ N% under the 90-day observed median | inflated list prices |
| Percentile rank | in the cheapest N% ever logged | "sale" prices that are just Tuesday |
| List discount | ≥ N% off list | only counts as corroboration, never alone |

Plus a cooldown: once alerted, the same SKU stays quiet for 12 hours unless it
drops another 3%.

The cost of this design is that it needs history before it is smart. Give it a
week of polling on a new SKU before you trust its median. Until then only your
explicit `target_price` fires, which is the correct behavior — a bot with no
data should defer to your judgment, not fake confidence.

## Safety model

Buying things automatically deserves more than one guard, so:

- **The approval token is a payment nonce.** HMAC-signed, bound to sku + price +
  quantity, expires in 15 minutes, and single-use — enforced by a conditional
  `UPDATE` in SQLite, so double-tapping the notification cannot place two orders.
- **A spend ceiling that approval cannot override.** `DEALBOT_MAX_ORDER_TOTAL` is
  checked when the alert is built *and* again inside checkout. Above it, the
  notification's button links to Best Buy instead of to a purchase.
- **Opt-in per item.** Only watchlist entries with `autobuy_eligible: true` can
  ever trigger checkout. Category-discovery finds are permanently alert-only —
  the bot will never buy something you did not name.
- **The price is re-read at checkout.** If the order total comes back far above
  what you approved, it aborts. You approved a number, not a product.
- **Dry run by default.** `DEALBOT_DRY_RUN_CHECKOUT=true` stops one click short of
  ordering and sends you a screenshot of the filled-in page.
- **No card number anywhere.** The card lives saved in your Best Buy account.
  This service holds at most a CVV, from the environment, never the repo.

## Setup

```bash
cp .env.example .env          # fill in the keys
cp watchlist.example.yml watchlist.yml
openssl rand -hex 32          # -> DEALBOT_APPROVAL_SECRET

pip install -e ".[dev]"
playwright install chromium

dealbot test-notify           # confirm the phone pings
dealbot poll                  # one cycle, prints what would have fired
```

Sign in once, by hand, so checkout has a real session to reuse:

```bash
dealbot login                 # headful browser; sign in, save your card, press Enter
```

Automating the login form is what gets accounts flagged. Reusing the cookies a
human session left behind is what a browser extension does. Do it the second way.

### Deploy

```bash
fly launch --no-deploy && fly volumes create dealbot_data --size 1
fly secrets set DEALBOT_BESTBUY_API_KEY=... DEALBOT_APPROVAL_SECRET=... \
                DEALBOT_TELEGRAM_BOT_TOKEN=... DEALBOT_TELEGRAM_CHAT_ID=...
fly deploy
```

Or `docker compose up -d` on any box with a public URL.

Two deployment details that matter: the machine must not scale to zero (a
sleeping watcher misses the drop), and `DEALBOT_PUBLIC_BASE_URL` must be
reachable from your phone or the Approve button goes nowhere.

The browser profile lives on the mounted volume. Copy it up after `dealbot login`,
or run `login` once on the box via `fly ssh console`.

### Going live

1. Run with `CHECKOUT_ENABLED=false` for a week. Tune thresholds against real alerts.
2. Set `CHECKOUT_ENABLED=true`, keep `DRY_RUN_CHECKOUT=true`. Approve a few deals and
   read the screenshots — that is the page it would have submitted.
3. Only then set `DRY_RUN_CHECKOUT=false`, with `MAX_ORDER_TOTAL` set low at first.

## What this will not do

Worth saying plainly:

- **Best Buy's terms prohibit automated purchasing.** This is built for personal
  use at human scale — one account, one item, a poll every few minutes, and a
  person tapping Approve each time. It is not built to scale and you should not
  point it at scarce inventory.
- **It will lose a GPU drop.** Best Buy fronts checkout with Akamai bot
  detection and queueing. Against a 30-second sellout, a headless browser will
  hit a queue or a challenge page. This is a tool for catching genuine markdowns
  on things that are actually in stock, which is a much more winnable game.
- **The selectors will break.** Retail markup changes without notice. Everything
  DOM-dependent is pinned in the `SEL` dict at the top of `checkout.py`; that is
  the one place to fix when a run starts failing.
- **A "failed" checkout is not proof nothing happened.** If it clicks Place Order
  and never sees a confirmation, it tells you to check your account rather than
  guessing. Do check.

## Layout

| File | Role |
|---|---|
| `dealscore.py` | decides what counts as a real discount |
| `watcher.py` | poll loop: fetch → log → score → alert |
| `sources/bestbuy_api.py` | official Developer API client |
| `approval.py` | signed single-use purchase tokens |
| `checkout.py` | Playwright cart-to-order flow |
| `server.py` | `/approve/{token}`, `/deny/{token}`, `/healthz` |
| `notifiers/` | Telegram and ntfy delivery |

```bash
pytest    # 18 tests, no network
```
