<div align="center">

# Temp Mail & OTP Telegram Bot

**A self-hostable Telegram bot for temporary Mail.tm inboxes and one-time-code notifications.**

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![aiogram 3](https://img.shields.io/badge/aiogram-3-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)](#testing)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

</div>

Create and manage temporary email addresses from Telegram, receive new-message alerts, and detect likely OTP / verification codes. The bot is built with asynchronous Python, aiogram 3, Mail.tm, and SQLite. It includes a persistent emoji menu, user mailbox controls, premium limits, and a button-based administrator panel.

> **Important:** This is a community project that uses the third-party Mail.tm service. It is intended for authorized testing and learning—not for sensitive accounts, account recovery, or long-term email. Mail.tm controls availability, retention, rate limits, and acceptable use. Review [Mail.tm's terms and documentation](https://docs.mail.tm/) before use.

## Highlights

- **Telegram-first interface:** persistent bottom keyboard with clear icon labels, mailbox actions, message history, and admin controls.
- **Temporary inboxes:** discover available Mail.tm domains, create and delete mailboxes, and associate each mailbox with its owner.
- **OTP notifications:** poll for new messages, avoid duplicate alerts, and conservatively detect common verification-code patterns.
- **Admin dashboard:** view service statistics and API health; adjust free and premium mailbox limits; set retention; enable maintenance; grant or remove premium access; and broadcast announcements.
- **Privacy-conscious storage:** encrypt Mail.tm account credentials at rest using Fernet; do not log provider tokens or email bodies.
- **Private test mode:** optionally restrict bot access to the configured administrator and explicitly allowlisted tester IDs.
- **Deployment-ready:** includes a Render Background Worker blueprint and Dockerfile. Persistent storage is required for durable SQLite data.

## Requirements

- Python 3.11 or newer
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- A securely stored Fernet encryption key
- Network access to Telegram and the Mail.tm API

## Quick start

```bash
git clone https://github.com/akashplaypoint-dot/temp-mail-telegram-bot.git
cd temp-mail-telegram-bot
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Generate a Fernet key and place it, together with your Telegram bot token, in `.env`:

```bash
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Set `FERNET_KEY` and `BOT_TOKEN` in `.env`, then start the bot:

```bash
python -m app.main
```

Keep `.env`, the Fernet key, Telegram token, and database out of version control. Back up the encryption key securely: without it, encrypted mailbox credentials cannot be recovered.

## Configuration

| Variable | Required | Default | Description |
|---|:---:|---|---|
| `BOT_TOKEN` | Yes | — | Telegram Bot API token. Treat as a secret. |
| `FERNET_KEY` | Yes | — | Fernet key used to encrypt stored Mail.tm credentials. |
| `ADMIN_TELEGRAM_ID` | No | `8404092630` | Numeric Telegram ID with administrator permissions. Change this for your deployment. |
| `DATABASE_PATH` | No | `data/temp_mail.sqlite3` | SQLite database location. |
| `MAILTM_BASE_URL` | No | `https://api.mail.tm` | Mail.tm API base URL. |
| `POLL_INTERVAL` | No | `60` | Inbox polling interval in seconds; minimum is 30. |
| `FREE_EMAIL_LIMIT` | No | `3` | Maximum active mailboxes for a free user. |
| `PREMIUM_EMAIL_LIMIT` | No | `10` | Maximum active mailboxes for a premium user. |
| `RETENTION_DAYS` | No | `7` | Local message metadata and OTP retention period. Does not control Mail.tm mailbox lifetime. |
| `PRIVATE_TESTER_ONLY` | No | `false` | Set to `true` to restrict bot access to the administrator and listed tester IDs. |
| `PRIVATE_TESTER_IDS` | No | — | Comma-separated Telegram numeric IDs allowed in private test mode. These IDs do **not** receive admin permissions. |

The complete example configuration is in [`.env.example`](.env.example).

## User and administrator controls

Users interact through the bottom menu to create or delete a mailbox, refresh its inbox, and review message history. Admins can open the admin panel or use these commands:

| Command | Purpose |
|---|---|
| `/admin` | Open administrator controls |
| `/stats` | View bot statistics and service status |
| `/users` | List users |
| `/userinfo TELEGRAM_ID` | Inspect a user |
| `/broadcast MESSAGE` | Send an announcement |
| `/premium TELEGRAM_ID` | Grant premium access |
| `/remove_premium TELEGRAM_ID` | Remove premium access |
| `/maintenance on\|off` | Toggle maintenance mode |
| `/settings free_limit N` | Set the free mailbox limit |
| `/settings premium_limit N` | Set the premium mailbox limit |
| `/settings retention_days N` | Set local metadata retention |

Every administrative action is restricted to `ADMIN_TELEGRAM_ID`. Premium assignment is manual; payment processing is not included.

## Testing

Run the automated unit and mocked API tests locally:

```bash
pytest -q
```

These tests do not claim live Telegram polling, real Mail.tm delivery, or a completed hosting deployment. Use dedicated test accounts and comply with the provider's terms.

## Deployment notes

The included [`render.yaml`](render.yaml) describes a Render Background Worker. Set `BOT_TOKEN` and `FERNET_KEY` as dashboard secrets and configure the persistent disk path for the SQLite database. Do not run multiple worker replicas against the same SQLite database.

Hosting availability and pricing can change. Verify the provider's current plan limits before deploying: a long-polling bot needs a continuously running worker, and ephemeral local storage can lose data when a service restarts.

## Security and privacy

- The bot stores encrypted provider credentials, user associations, message metadata, and detected OTPs for deduplication/history. Email message bodies are fetched for processing and are not persisted by the application.
- Local metadata and OTPs are deleted according to `RETENTION_DAYS`; this setting cannot guarantee that the upstream provider deletes its mailbox or messages.
- Restrict database and backup access. Keep `BOT_TOKEN` and `FERNET_KEY` secret, and rotate credentials if they are exposed.
- Temporary email should not be used for financial, sensitive, recovery, or otherwise important accounts.
- You are responsible for lawful, authorized use and for meeting Telegram and Mail.tm policies.

## Technology

Python 3.11+, [aiogram 3](https://docs.aiogram.dev/), asynchronous HTTP, SQLite, [cryptography / Fernet](https://cryptography.io/), [Mail.tm](https://docs.mail.tm/), and pytest.

## License

Released under the MIT License. See [`LICENSE`](LICENSE). Mail.tm is an independent service with its own terms and policies.
