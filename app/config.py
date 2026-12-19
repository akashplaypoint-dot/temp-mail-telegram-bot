from dataclasses import dataclass
import os

@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_id: int
    fernet_key: str
    database_path: str = "data/temp_mail.sqlite3"
    mailtm_base_url: str = "https://api.mail.tm"
    poll_interval: int = 60
    free_limit: int = 3
    premium_limit: int = 10
    retention_days: int = 7
    @classmethod
    def load(cls):
        token = os.getenv("BOT_TOKEN", "").strip()
        if not token:
            raise ValueError("BOT_TOKEN is required")
        key = os.getenv("FERNET_KEY", "").strip()
        if not key:
            raise ValueError("FERNET_KEY is required to encrypt provider credentials")
        return cls(token, int(os.getenv("ADMIN_TELEGRAM_ID", "8404092630")), key,
                   os.getenv("DATABASE_PATH", "data/temp_mail.sqlite3"),
                   os.getenv("MAILTM_BASE_URL", "https://api.mail.tm").rstrip("/"),
                   max(30, int(os.getenv("POLL_INTERVAL", "60"))),
                   max(0, int(os.getenv("FREE_EMAIL_LIMIT", "3"))),
                   max(0, int(os.getenv("PREMIUM_EMAIL_LIMIT", "10"))),
                   max(1, int(os.getenv("RETENTION_DAYS", "7"))))
