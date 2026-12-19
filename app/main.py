import asyncio, logging, secrets, string, re, html, time
from datetime import datetime, timedelta, timezone
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, CopyTextButton
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from app.config import Settings
from app.database.repository import Repository
from app.services.mailtm import MailTmClient, MailTmError
from app.services.otp_detector import extract_otp, plain_text

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log=logging.getLogger("temp-mail")
MENU=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Generate Email",callback_data="gen"),InlineKeyboardButton(text="My Emails",callback_data="emails")],[InlineKeyboardButton(text="Inbox",callback_data="inbox"),InlineKeyboardButton(text="Refresh Inbox",callback_data="refresh")],[InlineKeyboardButton(text="Help",callback_data="help"),InlineKeyboardButton(text="About",callback_data="about")]])
def account_kb(accounts):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=a["address"],callback_data=f"select:{a['id']}")] for a in accounts])
def detail_kb(aid):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Refresh Inbox",callback_data=f"refresh:{aid}"),InlineKeyboardButton(text="Message History",callback_data=f"history:{aid}")],[InlineKeyboardButton(text="Delete Email",callback_data=f"delete:{aid}")]])

def secure_password(): return secrets.token_urlsafe(24)
def random_local(): return "tm"+"".join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(14))

async def run():
    cfg=Settings.load(); repo=Repository(cfg.database_path,cfg.fernet_key); await repo.initialize()
    bot=Bot(cfg.bot_token,default=DefaultBotProperties(parse_mode=ParseMode.HTML)); dp=Dispatcher(); mail=MailTmClient(cfg.mailtm_base_url); await mail.open()
    async def owner(uid, aid): return await repo.get_account(uid,aid)
    async def inbox_for(uid, aid, chat_id, notify=False):
        a=await owner(uid,aid)
        if not a: return await bot.send_message(chat_id,"Email not found or not yours.",reply_markup=MENU)
        try:
            items=await mail.messages(a["token"])
        except MailTmError as e:
            if e.status in (401,404): await repo.deactivate(uid,aid); return await bot.send_message(chat_id,"This email account is no longer valid and has been marked inactive.",reply_markup=MENU)
            raise
        if not items: return await bot.send_message(chat_id,f"Inbox for <code>{html.escape(a['address'])}</code> is empty.",reply_markup=detail_kb(aid))
        sent=0
        for item in reversed(items):
            if await repo.message_exists(aid,item["id"]): continue
            detail=await mail.message(a["token"],item["id"])
            body=plain_text(detail.get("text") or "",detail.get("html") or [])
            otp=extract_otp(detail.get("subject",""),body)
            row=await repo.save_message(aid,item,otp)
            if not row: continue
            sender=item.get("from",{}); when=item.get("createdAt","")
            if notify:
                code=f"\nOTP: <code>{html.escape(otp)}</code>" if otp else ""
                msg=f"<b>NEW EMAIL RECEIVED</b>\n\nEmail: <code>{html.escape(a['address'])}</code>\nFrom: {html.escape(sender.get('name') or sender.get('address','Unknown'))}\nSubject: {html.escape(item.get('subject') or '(no subject)')}{code}\nReceived: {html.escape(when)} UTC"
                buttons=[]
                if otp: buttons.append(InlineKeyboardButton(text="Copy OTP",copy_text=CopyTextButton(text=otp)))
                buttons.append(InlineKeyboardButton(text="View Full Email",callback_data=f"view:{aid}:{item['id']}"))
                kb=InlineKeyboardMarkup(inline_keyboard=[buttons])
                try: await bot.send_message(uid,msg,reply_markup=kb); await repo.mark_notified(row); sent+=1
                except Exception as e: log.warning("Notification delivery failed (%s)",type(e).__name__)
            else:
                excerpt=body[:900] or item.get("intro","") or "(empty message)"
                code=f"\nOTP: <code>{html.escape(otp)}</code>" if otp else ""
                text=f"<b>{html.escape(item.get('subject') or '(no subject)')}</b>\nFrom: {html.escape(sender.get('name') or sender.get('address','Unknown'))}\nReceived: {html.escape(when)}{code}\n\n{html.escape(excerpt)}"
                await bot.send_message(chat_id,text,reply_markup=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="View Full Email",callback_data=f"view:{aid}:{item['id']}")]]))
                sent+=1
        if not notify and not sent: await bot.send_message(chat_id,"No new messages.",reply_markup=detail_kb(aid))
    @dp.message(CommandStart())
    async def start(m:Message):
        await repo.register(m.from_user.id,m.from_user.username); await m.answer("<b>Welcome to Temp Mail!</b>\n\nGenerate temporary email addresses and receive incoming messages directly inside Telegram.\n\nProvider: Mail.tm",reply_markup=MENU)
    @dp.callback_query(F.data=="gen")
    async def generate(c:CallbackQuery):
        uid=c.from_user.id; await repo.register(uid,c.from_user.username)
        if await repo.get_setting("maintenance","off")=="on": return await c.answer("The bot is under maintenance. Please try again later.",show_alert=True)
        accounts=await repo.get_accounts(uid); premium=await repo.is_premium(uid)
        configured=await repo.get_setting("premium_limit" if premium else "free_limit",cfg.premium_limit if premium else cfg.free_limit)
        if len(accounts)>=int(configured): return await c.answer(f"Active limit reached ({configured}).",show_alert=True)
        await c.answer("Creating email…")
        password=secure_password()
        try:
            domains=await mail.domains()
            if not domains: raise RuntimeError("No active public domain currently available")
            address=f"{random_local()}@{secrets.choice(domains)}"
            result=await mail.create_account(address,password)
            provider_id=result["id"]; _,token=await mail.token(address,password)
            retention=int(await repo.get_setting("retention_days",cfg.retention_days))
            expiry=None
            created=result.get("createdAt")
            if created:
                try: expiry=(datetime.fromisoformat(created.replace("Z","+00:00"))+timedelta(days=retention)).isoformat()
                except ValueError: pass
            aid=await repo.add_account(uid,provider_id,address,password,token,expiry)
            await c.message.answer(f"Email created\n\nAddress: <code>{html.escape(address)}</code>\nStatus: Active\nCreated: {html.escape(created or 'now')}\nLocal data retention: {retention} days; provider expiry is not guaranteed.\n\nPowered by Mail.tm",reply_markup=detail_kb(aid))
        except Exception as e:
            log.warning("Email creation failed (%s)",type(e).__name__); await c.message.answer("Could not create an email right now. Please try again later.",reply_markup=MENU)
    @dp.callback_query(F.data=="emails")
    async def emails(c:CallbackQuery):
        await c.answer(); arr=await repo.get_accounts(c.from_user.id)
        await c.message.answer("Your active emails:" if arr else "You have no active emails.",reply_markup=account_kb(arr) if arr else MENU)
    @dp.callback_query(F.data=="inbox")
    async def inbox(c:CallbackQuery):
        await c.answer(); arr=await repo.get_accounts(c.from_user.id)
        await c.message.answer("Choose an email:",reply_markup=account_kb(arr) if arr else MENU)
    @dp.callback_query(F.data.startswith("select:"))
    async def select(c:CallbackQuery):
        await c.answer(); aid=int(c.data.split(":")[1]); a=await owner(c.from_user.id,aid)
        if not a: return await c.message.answer("Email not found or not yours.",reply_markup=MENU)
        await c.message.answer(f"<code>{html.escape(a['address'])}</code>\nStatus: Active",reply_markup=detail_kb(aid))
    @dp.callback_query(F.data=="refresh")
    async def refresh_menu(c:CallbackQuery):
        await c.answer(); arr=await repo.get_accounts(c.from_user.id)
        await c.message.answer("Choose an email to refresh:",reply_markup=account_kb(arr) if arr else MENU)
    @dp.callback_query(F.data.startswith("refresh:"))
    async def refresh(c:CallbackQuery):
        await c.answer("Refreshing…"); aid=int(c.data.split(":")[1])
        try: await inbox_for(c.from_user.id,aid,c.message.chat.id)
        except Exception as e: log.warning("Inbox refresh failed (%s)",type(e).__name__); await c.message.answer("Inbox is temporarily unavailable.",reply_markup=MENU)
    @dp.callback_query(F.data.startswith("history:"))
    async def history(c:CallbackQuery):
        await c.answer(); aid=int(c.data.split(":")[1]); a=await owner(c.from_user.id,aid)
        if not a: return await c.message.answer("Email not found or not yours.")
        rows=await repo.message_history(c.from_user.id,aid)
        if not rows: return await c.message.answer("No retained message history.",reply_markup=detail_kb(aid))
        lines=[]
        for r in rows:
            code=f" | OTP <code>{html.escape(r['otp'])}</code>" if r["otp"] else ""
            lines.append(f"<b>{html.escape(r['subject'] or '(no subject)')}</b> | {html.escape(r['sender'] or 'Unknown')} | {html.escape(r['received_at'] or '')}{code}")
        await c.message.answer("<b>Recent message history</b>\n\n"+"\n\n".join(lines)[:3800],reply_markup=detail_kb(aid))
    @dp.callback_query(F.data.startswith("delete:"))
    async def delete(c:CallbackQuery):
        await c.answer(); aid=int(c.data.split(":")[1]); a=await owner(c.from_user.id,aid)
        if not a: return await c.message.answer("Email not found or not yours.",reply_markup=MENU)
        try:
            await mail.delete_account(a["token"],a["provider_id"])
            await repo.deactivate(c.from_user.id,aid)
            await c.message.answer("Email deleted from Mail.tm and marked inactive.",reply_markup=MENU)
        except Exception as e: log.warning("Account deletion failed (%s)",type(e).__name__); await c.message.answer("Provider deletion failed; the account remains active. Try again later.",reply_markup=MENU)
    @dp.callback_query(F.data.startswith("view:"))
    async def view(c:CallbackQuery):
        await c.answer(); _,aid,mid=c.data.split(":",2); a=await owner(c.from_user.id,int(aid))
        if not a: return await c.message.answer("Email not found or not yours.")
        try:
            d=await mail.message(a["token"],mid); body=plain_text(d.get("text") or "",d.get("html") or [])[:3500]
            otp=extract_otp(d.get("subject",""),body); code=f"\nOTP: <code>{html.escape(otp)}</code>" if otp else ""
            await c.message.answer(f"<b>{html.escape(d.get('subject') or '(no subject)')}</b>\nFrom: {html.escape(d.get('from',{}).get('address',''))}{code}\n\n{html.escape(body) or '(empty message)'}")
        except Exception as e: log.warning("Message retrieval failed (%s)",type(e).__name__); await c.message.answer("Unable to retrieve that message.")
    @dp.callback_query(F.data=="help")
    async def help_(c:CallbackQuery): await c.answer(); await c.message.answer("Generate an address, then use My Emails or Inbox to check it. Incoming messages are checked approximately every minute. Avoid using temporary email for sensitive or account-recovery messages.",reply_markup=MENU)
    @dp.callback_query(F.data=="about")
    async def about(c:CallbackQuery): await c.answer(); await c.message.answer("Temp Mail is a Telegram interface to Mail.tm. Email service availability and retention are controlled by Mail.tm; no unrestricted or guaranteed mailbox service is implied.",reply_markup=MENU)
    def admin(uid): return uid==cfg.admin_id
    @dp.message(Command("admin"))
    async def admin_cmd(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        s=await repo.stats(); await m.answer(f"<b>Admin</b>\nUsers: {s['users']} (active 7d: {s['active_users']})\nEmail accounts: {s['accounts']} (active: {s['active_accounts']})\nPremium users: {s['premium']}\nAPI health: checked on next request\nCommands: /stats /premium ID /remove_premium ID /maintenance on|off /settings free_limit N /settings premium_limit N /settings retention_days N /users /userinfo ID /broadcast TEXT")
    @dp.message(Command("stats"))
    async def stats(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        s=await repo.stats(); await m.answer("\n".join(f"{k}: {v}" for k,v in s.items()))
    @dp.message(Command("users"))
    async def users(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        async with repo.connect() as db: rows=await (await db.execute("SELECT telegram_id,username,registered_at FROM users ORDER BY registered_at DESC LIMIT 50")).fetchall()
        await m.answer("Recent users:\n"+"\n".join(f"{r['telegram_id']} @{r['username'] or '-'} {r['registered_at']}" for r in rows)[:3800])
    @dp.message(Command("userinfo"))
    async def userinfo(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        parts=m.text.split(maxsplit=1)
        if len(parts)<2 or not parts[1].isdigit(): return await m.answer("Usage: /userinfo TELEGRAM_ID")
        u=int(parts[1]); a=await repo.get_accounts(u); await m.answer(f"User {u}; active email accounts: {len(a)}; premium: {await repo.is_premium(u)}")
    @dp.message(Command("premium"))
    async def premium(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        p=m.text.split()
        if len(p)!=2 or not p[1].isdigit(): return await m.answer("Usage: /premium TELEGRAM_ID")
        u=int(p[1]); await repo.register(u)
        async with repo.connect() as db: await db.execute("INSERT OR REPLACE INTO premium_users(telegram_id) VALUES(?)",(u,)); await db.commit()
        await m.answer("Premium granted.")
    @dp.message(Command("remove_premium"))
    async def remove_premium(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        p=m.text.split()
        if len(p)!=2 or not p[1].isdigit(): return await m.answer("Usage: /remove_premium TELEGRAM_ID")
        async with repo.connect() as db: await db.execute("DELETE FROM premium_users WHERE telegram_id=?",(int(p[1]),)); await db.commit()
        await m.answer("Premium removed.")
    @dp.message(Command("maintenance"))
    async def maintenance(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        p=m.text.split()
        if len(p)!=2 or p[1] not in ("on","off"): return await m.answer("Usage: /maintenance on|off")
        await repo.set_setting("maintenance",p[1]); await m.answer(f"Maintenance {p[1]}.")
    @dp.message(Command("settings"))
    async def settings(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        p=m.text.split()
        if len(p)!=3 or p[1] not in ("free_limit","premium_limit","retention_days") or not p[2].isdigit(): return await m.answer("Usage: /settings free_limit|premium_limit|retention_days VALUE")
        n=int(p[2]); await repo.set_setting(p[1],n); await m.answer(f"{p[1]} set to {n} for runtime limit settings. Retention changes affect newly created accounts only.")
    @dp.message(Command("broadcast"))
    async def broadcast(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        text=m.text.partition(" ")[2].strip()
        if not text: return await m.answer("Usage: /broadcast MESSAGE")
        async with repo.connect() as db: rows=await (await db.execute("SELECT telegram_id FROM users")).fetchall()
        sent=0
        for row in rows:
            try: await bot.send_message(row[0],html.escape(text)); sent+=1
            except Exception: pass
            await asyncio.sleep(.15)
        await m.answer(f"Broadcast delivered to {sent}/{len(rows)} users.")
    async def monitor():
        while True:
            try:
                keep=int(await repo.get_setting("retention_days",cfg.retention_days))
                await repo.prune_messages(keep)
                async with repo.connect() as db: ids=[r[0] for r in await (await db.execute("SELECT id FROM email_accounts WHERE active=1")).fetchall()]
                for aid in ids:
                    account_row=await repo.user_for_account(aid)
                    if account_row:
                        await inbox_for(account_row["telegram_id"],aid,account_row["telegram_id"],notify=True)
                        await asyncio.sleep(0.2)
            except asyncio.CancelledError: raise
            except Exception as e: log.warning("Monitor iteration failed (%s)",type(e).__name__)
            await asyncio.sleep(cfg.poll_interval)
    task=asyncio.create_task(monitor())
    try: await dp.start_polling(bot)
    finally:
        task.cancel(); await asyncio.gather(task,return_exceptions=True); await mail.close(); await bot.session.close()
if __name__=="__main__": asyncio.run(run())
