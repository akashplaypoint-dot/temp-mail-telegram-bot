import asyncio, logging, secrets, string, re, html, time, os
from datetime import datetime, timedelta, timezone
from aiogram import Bot, Dispatcher, F, BaseMiddleware
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, CopyTextButton, ReplyKeyboardMarkup, KeyboardButton, BotCommand
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from app.config import Settings
from app.database.repository import Repository
from app.services.mailtm import MailTmClient, MailTmError
from app.services.otp_detector import extract_otp, plain_text

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log=logging.getLogger("temp-mail")
MENU=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="➕ Generate Email"),KeyboardButton(text="📧 My Emails")],[KeyboardButton(text="📥 Inbox"),KeyboardButton(text="🔄 Refresh Inbox")],[KeyboardButton(text="❔ Help"),KeyboardButton(text="ℹ️ About")]],resize_keyboard=True,is_persistent=True,input_field_placeholder="Choose an action")
ADMIN_MENU=ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="➕ Generate Email"),KeyboardButton(text="📧 My Emails")],[KeyboardButton(text="📥 Inbox"),KeyboardButton(text="🔄 Refresh Inbox")],[KeyboardButton(text="❔ Help"),KeyboardButton(text="ℹ️ About")],[KeyboardButton(text="⚙️ Admin Panel")]],resize_keyboard=True,is_persistent=True,input_field_placeholder="Choose an action")
ADMIN_PANEL=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="📊 Statistics",callback_data="adm:stats"),InlineKeyboardButton(text="🩺 API Health",callback_data="adm:health")],[InlineKeyboardButton(text="🆓 Free Limit −",callback_data="adm:limit:free_limit:-"),InlineKeyboardButton(text="Free Limit +",callback_data="adm:limit:free_limit:+")],[InlineKeyboardButton(text="⭐ Premium Limit −",callback_data="adm:limit:premium_limit:-"),InlineKeyboardButton(text="Premium Limit +",callback_data="adm:limit:premium_limit:+")],[InlineKeyboardButton(text="🗃 Retention",callback_data="adm:retention"),InlineKeyboardButton(text="🛠 Maintenance",callback_data="adm:maintenance")],[InlineKeyboardButton(text="👑 Grant Premium",callback_data="adm:grant"),InlineKeyboardButton(text="➖ Remove Premium",callback_data="adm:remove")],[InlineKeyboardButton(text="📣 Broadcast",callback_data="adm:broadcast")]])
def account_kb(accounts):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=a["address"],callback_data=f"select:{a['id']}")] for a in accounts])
def detail_kb(aid):
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Refresh Inbox",callback_data=f"refresh:{aid}"),InlineKeyboardButton(text="Message History",callback_data=f"history:{aid}")],[InlineKeyboardButton(text="Delete Email",callback_data=f"delete:{aid}")]])

def secure_password(): return secrets.token_urlsafe(24)
def random_local(): return "tm"+"".join(secrets.choice(string.ascii_lowercase+string.digits) for _ in range(14))

async def run():
    cfg=Settings.load(); repo=Repository(cfg.database_path,cfg.fernet_key); await repo.initialize()
    bot=Bot(cfg.bot_token,default=DefaultBotProperties(parse_mode=ParseMode.HTML)); dp=Dispatcher(); mail=MailTmClient(cfg.mailtm_base_url); await mail.open()
    if os.getenv("PRIVATE_TESTER_ONLY","false").lower()=="true":
        tester_ids={cfg.admin_id}
        tester_ids.update(int(value) for value in os.getenv("PRIVATE_TESTER_IDS","").split(",") if value.strip().isdigit())
        class PrivateTesterGate(BaseMiddleware):
            async def __call__(self, handler, event, data):
                user=getattr(event,"from_user",None)
                if user and user.id not in tester_ids:
                    if isinstance(event,CallbackQuery): await event.answer(f"Private test only. Your Telegram ID: {user.id}",show_alert=True)
                    elif isinstance(event,Message): await event.answer(f"This bot is in private test mode. Your Telegram ID is <code>{user.id}</code>.")
                    return None
                return await handler(event,data)
        gate=PrivateTesterGate(); dp.message.outer_middleware.register(gate); dp.callback_query.outer_middleware.register(gate)
    await bot.set_my_commands([BotCommand(command="start",description="Open main menu"),BotCommand(command="help",description="How to use Temp Mail")])
    admin_pending={}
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
        await repo.register(m.from_user.id,m.from_user.username); await m.answer("<b>Welcome to Temp Mail!</b>\n\nGenerate temporary email addresses and receive incoming messages directly inside Telegram.\n\nPowered by Mail.tm",reply_markup=ADMIN_MENU if admin(m.from_user.id) else MENU)
    @dp.message(F.text=="⚙️ Admin Panel")
    async def admin_panel_from_menu(m:Message):
        if not admin(m.from_user.id): return await m.answer("Not authorized.",reply_markup=MENU)
        s=await repo.stats(); await m.answer(f"<b>⚙️ Admin Dashboard</b>\nUsers: {s['users']} | Active: {s['active_users']}\nMailboxes: {s['active_accounts']} active\nPremium: {s['premium']}",reply_markup=ADMIN_PANEL)
    @dp.message(F.text=="➕ Generate Email")
    async def generate_from_menu(m:Message):
        uid=m.from_user.id; await repo.register(uid,m.from_user.username)
        if await repo.get_setting("maintenance","off")=="on": return await m.answer("The bot is under maintenance. Please try again later.",reply_markup=MENU)
        accounts=await repo.get_accounts(uid); premium=await repo.is_premium(uid)
        configured=await repo.get_setting("premium_limit" if premium else "free_limit",cfg.premium_limit if premium else cfg.free_limit)
        if len(accounts)>=int(configured): return await m.answer(f"Active limit reached ({configured}).",reply_markup=MENU)
        password=secure_password()
        try:
            domains=await mail.domains()
            if not domains: raise RuntimeError("No active public domain currently available")
            address=f"{random_local()}@{secrets.choice(domains)}"; result=await mail.create_account(address,password)
            provider_id=result["id"]; _,token=await mail.token(address,password)
            retention=int(await repo.get_setting("retention_days",cfg.retention_days)); created=result.get("createdAt"); expiry=None
            if created:
                try: expiry=(datetime.fromisoformat(created.replace("Z","+00:00"))+timedelta(days=retention)).isoformat()
                except ValueError: pass
            aid=await repo.add_account(uid,provider_id,address,password,token,expiry)
            await m.answer(f"<b>Email created</b>\n\n📧 <code>{html.escape(address)}</code>\nStatus: Active\nCreated: {html.escape(created or 'now')}\nLocal data retention: {retention} days. Provider expiry is not guaranteed.\n\nPowered by Mail.tm",reply_markup=detail_kb(aid))
        except Exception as e:
            log.warning("Email creation failed (%s)",type(e).__name__); await m.answer("Could not create an email right now. Please try again later.",reply_markup=MENU)
    @dp.message(F.text=="📧 My Emails")
    async def emails_from_menu(m:Message):
        arr=await repo.get_accounts(m.from_user.id)
        await m.answer("Your active emails:" if arr else "You have no active emails. Choose Generate Email to create one.",reply_markup=account_kb(arr) if arr else MENU)
    @dp.message(F.text=="📥 Inbox")
    async def inbox_from_menu(m:Message):
        arr=await repo.get_accounts(m.from_user.id)
        await m.answer("Choose an email to open its inbox:",reply_markup=account_kb(arr) if arr else MENU)
    @dp.message(F.text=="🔄 Refresh Inbox")
    async def refresh_from_menu(m:Message):
        arr=await repo.get_accounts(m.from_user.id)
        await m.answer("Choose an email to refresh:",reply_markup=account_kb(arr) if arr else MENU)
    @dp.message(F.text=="❔ Help")
    async def help_from_menu(m:Message): await m.answer("Tap Generate Email, copy the address, then use Refresh Inbox to check for messages. Avoid using temporary email for sensitive or recovery messages.",reply_markup=MENU)
    @dp.message(F.text=="ℹ️ About")
    async def about_from_menu(m:Message): await m.answer("Temp Mail is a Telegram interface to Mail.tm. Provider availability and mailbox retention are controlled by Mail.tm; no unrestricted or guaranteed service is implied.",reply_markup=MENU)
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
        s=await repo.stats(); await m.answer(f"<b>⚙️ Admin Dashboard</b>\n\n👥 Users: {s['users']} (active 7d: {s['active_users']})\n📧 Mailboxes: {s['active_accounts']} active / {s['accounts']} total\n⭐ Premium users: {s['premium']}\nUse the controls below to manage limits, retention, maintenance, premium access and announcements.",reply_markup=ADMIN_PANEL)
    @dp.callback_query(F.data.startswith("adm:"))
    async def admin_panel_action(c:CallbackQuery):
        if not admin(c.from_user.id): return await c.answer("Not authorized.",show_alert=True)
        parts=c.data.split(":"); action=parts[1]
        if action=="stats":
            s=await repo.stats(); await c.answer(); return await c.message.answer(f"📊 <b>Statistics</b>\nUsers: {s['users']}\nActive users (7d): {s['active_users']}\nActive mailboxes: {s['active_accounts']}\nTotal mailboxes: {s['accounts']}\nPremium users: {s['premium']}",reply_markup=ADMIN_PANEL)
        if action=="health":
            try: domains=await mail.domains(); status=f"✅ Mail.tm API reachable; {len(domains)} available public domains."
            except Exception: status="⚠️ Mail.tm API is currently unavailable."
            await c.answer(); return await c.message.answer(status,reply_markup=ADMIN_PANEL)
        if action=="limit":
            key=parts[2]; step=1 if parts[3]=="+" else -1; default=cfg.free_limit if key=="free_limit" else cfg.premium_limit
            value=max(0,min(100,int(await repo.get_setting(key,default))+step)); await repo.set_setting(key,value)
            await c.answer(f"{key.replace('_',' ').title()}: {value}")
            return await c.message.answer(f"Updated <b>{key.replace('_',' ').title()}</b> to {value}.",reply_markup=ADMIN_PANEL)
        if action=="maintenance":
            value="off" if await repo.get_setting("maintenance","off")=="on" else "on"; await repo.set_setting("maintenance",value); await c.answer(f"Maintenance {value}")
            return await c.message.answer(f"Maintenance mode: <b>{value.upper()}</b>",reply_markup=ADMIN_PANEL)
        if action=="retention":
            kb=InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=f"{d} days",callback_data=f"adm:retention_set:{d}") for d in (1,3,7,14,30)],[InlineKeyboardButton(text="Back to Admin",callback_data="adm:stats")]])
            await c.answer(); return await c.message.answer("Choose message metadata retention:",reply_markup=kb)
        if action=="retention_set":
            days=max(1,min(90,int(parts[2]))); await repo.set_setting("retention_days",days); await c.answer(f"Retention: {days} days")
            return await c.message.answer(f"Message metadata retention set to {days} days.",reply_markup=ADMIN_PANEL)
        if action in ("grant","remove","broadcast"):
            admin_pending[c.from_user.id]=action; await c.answer()
            prompt={"grant":"Send the Telegram user ID to grant premium access:","remove":"Send the Telegram user ID to remove premium access:","broadcast":"Send the announcement text to broadcast:"}[action]
            return await c.message.answer(prompt)
        await c.answer("Unknown action.",show_alert=True)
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
    @dp.message(F.text)
    async def admin_panel_input(m:Message):
        action=admin_pending.pop(m.from_user.id,None)
        if not action: return
        if not admin(m.from_user.id): return await m.answer("Not authorized.")
        value=(m.text or "").strip()
        if action in ("grant","remove"):
            if not value.isdigit():
                admin_pending[m.from_user.id]=action
                return await m.answer("Please send a numeric Telegram user ID.")
            uid=int(value); await repo.register(uid)
            async with repo.connect() as db:
                if action=="grant": await db.execute("INSERT OR REPLACE INTO premium_users(telegram_id) VALUES(?)",(uid,))
                else: await db.execute("DELETE FROM premium_users WHERE telegram_id=?",(uid,))
                await db.commit()
            return await m.answer("Premium granted." if action=="grant" else "Premium removed.",reply_markup=ADMIN_PANEL)
        if action=="broadcast":
            async with repo.connect() as db: rows=await (await db.execute("SELECT telegram_id FROM users")).fetchall()
            sent=0
            for row in rows:
                try: await bot.send_message(row[0],html.escape(value)); sent+=1
                except Exception: pass
                await asyncio.sleep(.15)
            return await m.answer(f"Broadcast delivered to {sent}/{len(rows)} users.",reply_markup=ADMIN_PANEL)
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
