# ProxyBot — Stage 1

Initial runnable scaffold is supplied as the `proxybot-stage1.zip` project archive in the accompanying ChatGPT response.

## Stack
- Python 3.12, FastAPI dashboard, SQLAlchemy, PostgreSQL
- APScheduler (Asia/Tehran; 07:00, 14:00, 21:00)
- aiogram Telegram publisher
- OpenAI API content adapter
- Docker Compose

## Setup
1. Extract the archive and copy `.env.example` to `.env`.
2. Set `SECRET_KEY`, `ADMIN_PASSWORD`, `POSTGRES_PASSWORD`, `DATABASE_URL`, Telegram bot/channel values and optional `OPENAI_API_KEY`.
3. Run `docker compose up -d --build`.
4. Open the dashboard through an HTTPS reverse proxy.

## Scope and safety
Stage 1 includes the dashboard, database models, schedule, API content adapter, Telegram text publisher, safe MTProto-link parsing and TCP reachability checks. TCP reachability is not proof of a functioning MTProto tunnel. End-to-end MTProto testing, speed benchmarking, best-three selection, image pipeline and fully automated proxy-post composition are intentionally deferred to Stage 2. Never publish unverified proxies.

Never commit `.env` or credentials.