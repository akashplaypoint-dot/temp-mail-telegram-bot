# Temp Mail Telegram Bot

An asynchronous Telegram bot that creates Mail.tm mailboxes and forwards new-message alerts. Intended for controlled testing; Mail.tm is a third-party temporary-email service, not unrestricted commercial email infrastructure. Provider availability, mailbox longevity, permitted use, and rate limits are controlled by Mail.tm. Attribution is shown in the bot.

## Features

- Aiogram 3 asynchronous bot with a persistent bottom reply-keyboard menu, icon-labeled actions, and Telegram command-menu shortcuts.
- Admin button dashboard for statistics/API health, free and premium limit adjustments, maintenance toggle, retention choices, premium grant/removal, and announcements.
- Mail.tm domain lookup, account creation, token authentication, message polling/detail retrieval, and account deletion using documented endpoints.
- Per-Telegram-user address association and encrypted provider password/token storage (Fernet).
- Independent mailbox handling, free/premium active-account limits, manual premium grants, and admin configuration.
- Polling-based inbox notifications with message deduplication, conservative OTP extraction, safe HTML-to-text conversion, owner checks, and admin commands.
- Optional `PRIVATE_TESTER_ONLY=true` mode limits all bot updates to the configured admin/tester Telegram ID.
- SQLite database and Render Background Worker configuration.

## Requirements and local setup

Python 3.11+ is required. Create an isolated virtual environment and install requirements:

```bash
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Generate an encryption key using `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`, set `FERNET_KEY` in `.env`, and provide the Telegram bot token as `BOT_TOKEN`. Never commit `.env` or the database. Start with `python -m app.main`.

## Environment variables

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `BOT_TOKEN` | Yes | — | Telegram bot token; secret |
| `FERNET_KEY` | Yes | — | Fernet key to encrypt Mail.tm credentials; back up securely |
| `ADMIN_TELEGRAM_ID` | No | `8404092630` | Sole Telegram admin ID |
| `DATABASE_PATH` | No | `data/temp_mail.sqlite3` | SQLite path |
| `MAILTM_BASE_URL` | No | `https://api.mail.tm` | API base URL |
| `POLL_INTERVAL` | No | `60` | Poll cycle delay in seconds (minimum 30) |
| `FREE_EMAIL_LIMIT` | No | `3` | Free active mailbox cap |
| `PREMIUM_EMAIL_LIMIT` | No | `10` | Premium active mailbox cap |
| `RETENTION_DAYS` | No | `7` | Displayed local retention expectation; provider expiration is not guaranteed |
| `PRIVATE_TESTER_ONLY` | No | `false` | If `true`, restricts bot access to `ADMIN_TELEGRAM_ID` and IDs in `PRIVATE_TESTER_IDS` for private testing |

## Admin commands

`/admin`, `/stats`, `/users`, `/userinfo TELEGRAM_ID`, `/broadcast MESSAGE`, `/premium TELEGRAM_ID`, `/remove_premium TELEGRAM_ID`, `/maintenance on|off`, `/settings free_limit N`, `/settings premium_limit N`, `/settings retention_days N`. Stored message metadata and detected OTPs older than this setting are removed during monitor cycles. Every command checks the configured numeric admin ID. Premium is manually assigned; payment processing is not included.

## Mail.tm API

The client uses official documented API operations: `GET /domains`, `POST /accounts`, `POST /token`, authenticated `GET /messages`, `GET /messages/{id}`, `GET /me` (available at client level), and `DELETE /accounts/{id}`. See [Mail.tm documentation](https://docs.mail.tm/). The official docs currently state a rate limit of 8 requests/second and advise delaying after HTTP 429. This bot polls conservatively; users must comply with provider terms. No undocumented endpoint is assumed. Messages are listed per the documented first page (maximum 30 entries); message bodies are fetched only when unseen by this bot.

## Render deployment

Create a Render Background Worker from this repository using `render.yaml`; configure `BOT_TOKEN` and `FERNET_KEY` as secrets in the Render dashboard. Configure `ADMIN_TELEGRAM_ID` if needed. The blueprint uses a persistent disk at `/var/data` and points SQLite to `/var/data/temp_mail.sqlite3`. Do not run multiple worker replicas against SQLite. Deploy only after reviewing provider terms and testing with authorized accounts. The worker uses long polling; it does not expose an HTTP health endpoint. Render process health and logs should be monitored in the dashboard.

## Security and privacy

Credentials are encrypted at rest with Fernet; keep the key private and durable. Losing it makes stored provider credentials unrecoverable. Logs intentionally omit tokens and message content. Email bodies are not persisted; metadata and OTP are stored for local deduplication and message history, with retention configuration planned for a future cleanup job. SQLite and backup access remain the operator's responsibility. Use a persistent disk and restrictive access controls. Do not rely on temporary inboxes for sensitive, recovery, or long-term communications.

## Testing

Run `pytest -q`. Tests are local unit and mocked-API tests; no Telegram live polling, real Mail.tm mailbox, Render deployment, or live delivery has been claimed or verified.

## License

MIT; see `LICENSE`. Mail.tm is a separate service and its terms apply independently.
