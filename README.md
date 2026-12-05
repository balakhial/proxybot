# ProxyBot — Stage 3 (MTProto + editorial image posts)

ProxyBot is a Persian-language Telegram channel automation project. This stage adds public-source collection, strict Telegram proxy-link parsing, end-to-end MTProto connection checks via Telethon, repeatability scoring, test history, and scheduled pool refresh.

## What this stage does
- Fetches only explicitly configured HTTPS GitHub raw sources.
- Parses `tg://proxy` and `https://t.me/proxy` links; ignores malformed entries and non-public IP literals.
- Deduplicates by server/port/secret.
- Uses Telethon's MTProxy transport and Telegram's `help.getConfig` RPC for an end-to-end test.
- Repeats each test twice and stores each attempt in `proxy_tests`.
- Marks only consistently successful proxies as `mtproto_ok`.
- Provides `select_top_proxies()` with a minimum score threshold.
- Refreshes the pool every 30 minutes, 15 minutes before each publish slot, at startup, and from the authenticated dashboard. A publish-time fallback refresh runs if fewer than three fresh, unused eligible proxies remain. Concurrent refresh triggers are serialized.
- Generates short Persian editorial content through the configured OpenAI API.
- Retrieves a landscape photo from Pexels, validates the CDN host and image MIME type, and includes photographer credit.
- Builds a Telegram photo caption with exactly three MTProto deep links.
- Re-tests all three selected proxies immediately before sending; any failure aborts publication.
- Uses an expiring signed admin session cookie (12 hours).

**Important:** this is not yet a throughput benchmark. Latency and repeatability are scored; the dashboard must not describe the score as bandwidth. A single VPS measures reachability from that VPS/network only, not from every Iranian mobile/fixed operator.

## Configure
Copy `.env.example` to `.env`. Set strong secrets and these Telegram values:

- `TELEGRAM_API_ID` and `TELEGRAM_API_HASH`: obtain them from `my.telegram.org`.
- `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL_ID`: for later publishing.
- `OPENAI_API_KEY`: for Persian editorial content generation.
- `PEXELS_API_KEY`: for licensed image search/download and attribution.

Never commit `.env`. Keep `STAGE1_SAFE_MODE=true` until Stage 3 has been installed and dry-run-tested. Only then change it to `false` to permit automatic publication.

## Run with Docker

```bash
cp .env.example .env
# edit .env

docker compose up -d --build
docker compose logs -f app
```

The dashboard listens on `127.0.0.1:8000`; expose it only through an HTTPS reverse proxy. The default admin password must be changed before deployment.

## Schedule
Default timezone is `Asia/Tehran`; publish slots are 07:00, 14:00, and 21:00. Pool refresh runs at startup, every 30 minutes, and 15 minutes before each publish slot. Proxies that previously qualified for publication are re-tested after 25 minutes of age and are prioritized ahead of the failed-proxy backlog, so healthy endpoints do not permanently age out of the 40-minute publication freshness window. Refresh operations are serialized; if a scheduled preflight was missed and fewer than three fresh, unused proxies remain, the publish job performs an on-demand refresh before deciding whether to create a draft. Publishing intentionally remains fail-closed in safe mode.

## Current limitations / Stage 4
- No throughput measurement or multi-ISP probe agents yet.
- Daily occasions/anniversaries are not yet independently sourced and verified; content categories are mixed/random.
- FakeTLS (`ee`-secret) proxies are parsed but intentionally fail closed because this Telethon transport does not natively support FakeTLS.
- Auto-publishing is implemented but remains disabled by `STAGE1_SAFE_MODE=true` until you validate credentials, connectivity, and a complete dry run.
- Source set is deliberately small and allowlisted; add sources only after reviewing their format and reliability.
- Telethon requires valid Telegram API credentials; without them tests fail closed.

## Security
Proxy endpoints are untrusted. Only HTTPS sources on the allowlisted GitHub hosts are fetched. Do not execute downloaded content. Keep admin credentials and Telegram/API secrets outside Git. Put the dashboard behind HTTPS and restrict access by firewall/VPN where possible.

## Verification notes
Five unit tests pass in the development workspace and Python syntax compilation passes. The container used to prepare this archive has no outbound DNS/package access, so the Telethon wheel could not be installed here; no live Telegram connection, Pexels/OpenAI API call, Telegram post, or Docker image build was executed. Docker will install the pinned dependencies on the target server. Do not treat unit tests as proof that any proxy currently works.

## Safe dry run before enabling automatic posting
1. Keep `STAGE1_SAFE_MODE=true` and `AUTO_PUBLISH=true`.
2. Start the stack and wait for the collector, or click the collection/test action in the dashboard.
3. Once at least three recent `mtproto_ok` rows exist, execute a single dry-run slot:

```bash
docker compose exec app python -c 'import asyncio; from app.scheduler import publish_job; asyncio.run(publish_job())'
```

4. Confirm a `draft` row is visible in the dashboard and inspect its caption. Safe mode must prevent the Telegram send.
5. Only after verifying the draft and checking that the Telegram bot can post to the target channel, set `STAGE1_SAFE_MODE=false`, then restart the app:

```bash
docker compose up -d --build
```

The next scheduled slot (07:00, 14:00, or 21:00 Tehran time) can publish automatically. If fewer than three fresh proxies pass the immediate retest, no post is sent. If the process crashes during an ambiguous Telegram send, the slot is marked `uncertain` and is not automatically resent to avoid duplicates.
