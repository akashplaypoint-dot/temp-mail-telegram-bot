import pytest
from cryptography.fernet import Fernet
from app.services.otp_detector import extract_otp, plain_text
from app.services.mailtm import MailTmClient, MailTmError
from app.database.repository import Repository

@pytest.mark.parametrize("subject,body,expected", [
    ("Your verification code", "Use code 482913 to continue", "482913"),
    ("Login OTP", "Your code is A7B9Q2", "A7B9Q2"),
    ("Invoice 2024", "Order number 8123456789", None),
    ("Hello", "Tracking 1234567890", None),
])
def test_otp_detector(subject, body, expected):
    assert extract_otp(subject, body) == expected

def test_html_is_text_only():
    assert "Hello" in plain_text("", ["<script>bad()</script><b>Hello</b>"])

class FakeResponse:
    def __init__(self,status,data): self.status=status; self.data=data
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def json(self,content_type=None): return self.data
    async def text(self): return str(self.data)
class FakeSession:
    def __init__(self,status=200,data=None): self.status=status; self.data=data; self.calls=[]
    def request(self,*args,**kwargs): self.calls.append((args,kwargs)); return FakeResponse(self.status,self.data or {})

@pytest.mark.asyncio
async def test_mailtm_documented_endpoint():
    s=FakeSession(data={"hydra:member":[{"domain":"example.test","isActive":True,"isPrivate":False}]})
    c=MailTmClient(session=s)
    assert await c.domains()==["example.test"]
    assert s.calls[0][0][1]=="https://api.mail.tm/domains"

@pytest.mark.asyncio
async def test_api_errors_are_typed():
    c=MailTmClient(session=FakeSession(429,{"detail":"slow down"}))
    with pytest.raises(MailTmError) as err: await c.messages("secret")
    assert err.value.status==429
    assert "secret" not in str(err.value)

@pytest.mark.asyncio
async def test_database_association_encryption_and_dedup(tmp_path):
    r=Repository(str(tmp_path/"data.sqlite3"),Fernet.generate_key().decode())
    await r.initialize(); await r.register(123,"alice")
    aid=await r.add_account(123,"provider-1","alice@example.test","pw","tok")
    assert (await r.get_account(123,aid))["token"]=="tok"
    assert await r.get_account(999,aid) is None
    item={"id":"message-1","from":{"address":"sender@example.test"},"subject":"OTP","createdAt":"now"}
    assert await r.save_message(aid,item,"234567") is not None
    assert await r.save_message(aid,item,"234567") is None
    assert await r.deactivate(999,aid) is False
    assert await r.deactivate(123,aid) is True

@pytest.mark.asyncio
async def test_user_registration_and_stats(tmp_path):
    r=Repository(str(tmp_path/"db.sqlite3"),Fernet.generate_key().decode()); await r.initialize()
    await r.register(12,"u"); await r.register(12,"updated")
    assert (await r.stats())["users"]==1

@pytest.mark.asyncio
async def test_message_retention_and_owner_scoped_history(tmp_path):
    r=Repository(str(tmp_path/"retention.sqlite3"),Fernet.generate_key().decode()); await r.initialize()
    await r.register(1,"one")
    aid=await r.add_account(1,"p1","one@example.test","pw","token")
    item={"id":"m1","from":{"address":"s@example.test"},"subject":"Verify","createdAt":"2026-01-01T00:00:00Z"}
    await r.save_message(aid,item,"472391")
    assert len(await r.message_history(1,aid))==1
    assert await r.message_history(2,aid)==[]
    async with r.connect() as db:
        await db.execute("UPDATE email_messages SET stored_at=datetime('now','-10 days')"); await db.commit()
    assert await r.prune_messages(7)==1
    assert await r.message_history(1,aid)==[]
