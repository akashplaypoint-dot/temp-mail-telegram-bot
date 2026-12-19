import aiosqlite, os, json
from contextlib import asynccontextmanager
from cryptography.fernet import Fernet

SCHEMA = '''
CREATE TABLE IF NOT EXISTS users (telegram_id INTEGER PRIMARY KEY, username TEXT, registered_at TEXT DEFAULT CURRENT_TIMESTAMP, last_active TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS email_accounts (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER NOT NULL REFERENCES users(telegram_id), provider_id TEXT NOT NULL, address TEXT NOT NULL, secret BLOB NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP, expires_at TEXT, active INTEGER NOT NULL DEFAULT 1, UNIQUE(address));
CREATE INDEX IF NOT EXISTS idx_accounts_user ON email_accounts(telegram_id,active);
CREATE TABLE IF NOT EXISTS email_messages (id INTEGER PRIMARY KEY AUTOINCREMENT, account_id INTEGER NOT NULL REFERENCES email_accounts(id) ON DELETE CASCADE, provider_message_id TEXT NOT NULL, sender TEXT, subject TEXT, received_at TEXT, otp TEXT, notified INTEGER DEFAULT 0, stored_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(account_id,provider_message_id));
CREATE TABLE IF NOT EXISTS processed_messages (provider_message_id TEXT PRIMARY KEY, processed_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS premium_users (telegram_id INTEGER PRIMARY KEY REFERENCES users(telegram_id), granted_at TEXT DEFAULT CURRENT_TIMESTAMP, expires_at TEXT);
CREATE TABLE IF NOT EXISTS admin_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS activity_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER, action TEXT NOT NULL, detail TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
'''
class Repository:
    def __init__(self, path, key): self.path=path; self.fernet=Fernet(key.encode() if isinstance(key,str) else key)
    @asynccontextmanager
    async def connect(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        db=await aiosqlite.connect(self.path); db.row_factory=aiosqlite.Row
        await db.execute("PRAGMA foreign_keys=ON")
        try: yield db
        finally: await db.close()
    async def initialize(self):
        async with self.connect() as db:
            await db.executescript(SCHEMA)
            cols=await (await db.execute("PRAGMA table_info(email_messages)")).fetchall()
            if "stored_at" not in {c["name"] for c in cols}:
                await db.execute("ALTER TABLE email_messages ADD COLUMN stored_at TEXT DEFAULT CURRENT_TIMESTAMP")
            await db.commit()
    async def register(self, uid, username=None):
        async with self.connect() as db:
            await db.execute("INSERT INTO users(telegram_id,username) VALUES(?,?) ON CONFLICT(telegram_id) DO UPDATE SET username=excluded.username,last_active=CURRENT_TIMESTAMP",(uid,username)); await db.commit()
    async def is_premium(self, uid):
        async with self.connect() as db: return await (await db.execute("SELECT 1 FROM premium_users WHERE telegram_id=? AND (expires_at IS NULL OR expires_at>CURRENT_TIMESTAMP)",(uid,))).fetchone() is not None
    async def add_account(self, uid, provider_id, address, password, token, expiry=None):
        blob=self.fernet.encrypt(json.dumps({"password":password,"token":token}).encode())
        async with self.connect() as db:
            cur=await db.execute("INSERT INTO email_accounts(telegram_id,provider_id,address,secret,expires_at) VALUES(?,?,?,?,?)",(uid,provider_id,address,blob,expiry)); await db.commit(); return cur.lastrowid
    async def get_accounts(self, uid, active_only=True):
        async with self.connect() as db:
            q="SELECT * FROM email_accounts WHERE telegram_id=?"+(" AND active=1" if active_only else "")+" ORDER BY id DESC"
            rows=await (await db.execute(q,(uid,))).fetchall(); result=[]
            for r in rows:
                d=dict(r); d.update(json.loads(self.fernet.decrypt(d["secret"]).decode())); result.append(d)
            return result
    async def get_account(self, uid, account_id): return next((a for a in await self.get_accounts(uid,False) if a["id"]==account_id),None)
    async def deactivate(self, uid, account_id):
        async with self.connect() as db:
            cur=await db.execute("UPDATE email_accounts SET active=0 WHERE telegram_id=? AND id=? AND active=1",(uid,account_id)); await db.commit(); return cur.rowcount>0
    async def save_message(self, account_id, item, otp=None):
        async with self.connect() as db:
            try:
                cur=await db.execute("INSERT INTO email_messages(account_id,provider_message_id,sender,subject,received_at,otp,notified) VALUES(?,?,?,?,?,?,0)",(account_id,item.get("id"),item.get("from",{}).get("address",""),item.get("subject",""),item.get("createdAt"),otp)); await db.commit(); return cur.lastrowid
            except aiosqlite.IntegrityError: return None
    async def message_exists(self, account_id, provider_message_id):
        async with self.connect() as db:
            return await (await db.execute("SELECT 1 FROM email_messages WHERE account_id=? AND provider_message_id=?",(account_id,provider_message_id))).fetchone() is not None
    async def mark_notified(self, row_id):
        async with self.connect() as db: await db.execute("UPDATE email_messages SET notified=1 WHERE id=?",(row_id,)); await db.commit()
    async def message_history(self, uid, account_id, limit=15):
        async with self.connect() as db:
            rows=await (await db.execute("SELECT m.sender,m.subject,m.received_at,m.otp FROM email_messages m JOIN email_accounts a ON a.id=m.account_id WHERE a.telegram_id=? AND a.id=? ORDER BY m.id DESC LIMIT ?",(uid,account_id,max(1,min(30,int(limit)))))).fetchall()
            return [dict(r) for r in rows]
    async def prune_messages(self, retention_days):
        async with self.connect() as db:
            cur=await db.execute("DELETE FROM email_messages WHERE stored_at < datetime('now', ?)",(f"-{max(1,int(retention_days))} days",)); await db.commit(); return cur.rowcount
    async def user_for_account(self, account_id):
        async with self.connect() as db: return await (await db.execute("SELECT telegram_id,address FROM email_accounts WHERE id=? AND active=1",(account_id,))).fetchone()
    async def set_setting(self,key,value):
        async with self.connect() as db: await db.execute("INSERT INTO admin_settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,str(value))); await db.commit()
    async def get_setting(self,key,default=None):
        async with self.connect() as db:
            r=await (await db.execute("SELECT value FROM admin_settings WHERE key=?",(key,))).fetchone(); return r[0] if r else default
    async def stats(self):
        async with self.connect() as db:
            return {k:(await (await db.execute(q)).fetchone())[0] for k,q in {"users":"SELECT count(*) FROM users","active_users":"SELECT count(*) FROM users WHERE last_active>datetime('now','-7 days')","accounts":"SELECT count(*) FROM email_accounts","active_accounts":"SELECT count(*) FROM email_accounts WHERE active=1","premium":"SELECT count(*) FROM premium_users"}.items()}
