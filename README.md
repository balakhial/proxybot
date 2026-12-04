# ProxyBot — MTProto channel automation

ProxyBot is a Persian-language Telegram channel automation project. It collects public MTProto proxy links from an explicit HTTPS allowlist, validates them through Telegram's MTProto API, selects candidates, generates Persian editorial content, retrieves an image from Pexels, and can publish scheduled posts to a Telegram channel.

## Features
- FastAPI admin dashboard with signed 12-hour session cookies.
- PostgreSQL storage for proxies, tests, settings, and publication history.
- Public-source collection from configured GitHub raw URLs.
- Strict parsing and deduplication of Telegram MTProto links.
- End-to-end MTProto checks using Telethon and Telegram `help.getConfig`.
- Repeated tests and a latency/reliability score (not a bandwidth benchmark).
- Persian editorial content through the OpenAI API.
- Pexels image retrieval with photographer attribution.
- Telegram photo posts containing three selected MTProto links.
- Scheduled publishing at 07:00, 14:00, and 21:00 Asia/Tehran.
- Fail-closed publishing: no post if three recently tested proxies are unavailable or a pre-publish retest fails.
- Safe mode enabled by default.

## Setup
1. Clone this repository.
2. Copy `.env.example` to `.env`.
3. Set strong unique values for `SECRET_KEY`, `ADMIN_PASSWORD`, and `POSTGRES_PASSWORD`.
4. Set `DATABASE_URL` to use the same PostgreSQL password as `POSTGRES_PASSWORD`.
5. Configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL_ID`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `OPENAI_API_KEY`, and `PEXELS_API_KEY`.
6. Add the Telegram bot as a channel administrator with permission to post messages and photos.
7. Start the stack:

```bash
docker compose up -d --build
docker compose logs -f app
```

The dashboard listens on `127.0.0.1:8000`. Put it behind HTTPS and restrict access by firewall or VPN.

## Safe first run
Keep `STAGE1_SAFE_MODE=true` while validating credentials and connectivity. Run one dry run:

```bash
docker compose exec app python -c 'import asyncio; from app.scheduler import publish_job; asyncio.run(publish_job())'
```

Inspect the dashboard and draft before changing `STAGE1_SAFE_MODE=false`. Automatic publishing should only be enabled after confirming the bot can post to the intended channel.

## Important limitations
- The score uses latency and repeatability; it does not measure throughput.
- A single server tests reachability from its own network, not every Iranian ISP or mobile operator.
- FakeTLS (`ee`) links are parsed but rejected by the current Telethon test path.
- No verified daily-calendar/occasion source or multi-ISP probe system is included.
- The Pexels, OpenAI, Telegram APIs, live proxy tests, and Docker image build must be validated in the deployment environment.

## Security
- Never commit `.env`, tokens, API keys, passwords, database dumps, or session files.
- Rotate any credential that has been shared or exposed.
- Treat collected proxy endpoints as untrusted input.
- Keep the dashboard behind HTTPS and network access controls.
