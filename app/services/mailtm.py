import aiohttp
import asyncio, time

class MailTmError(Exception):
    def __init__(self, status: int, message: str):
        self.status, self.message = status, message
        super().__init__(f"Mail.tm returned HTTP {status}: {message[:180]}")

class MailTmClient:
    def __init__(self, base_url="https://api.mail.tm", session=None):
        self.base_url = base_url.rstrip("/")
        self.session = session
        self._owns_session = session is None
        self._rate_lock = asyncio.Lock()
        self._last_request = 0.0
    async def open(self):
        if self.session is None:
            timeout = aiohttp.ClientTimeout(total=20, connect=8)
            self.session = aiohttp.ClientSession(timeout=timeout, headers={"User-Agent":"TempMailBot/1.0 (Mail.tm API client)"})
        return self
    async def close(self):
        if self._owns_session and self.session:
            await self.session.close(); self.session = None
    async def _request(self, method, path, *, token=None, json=None, params=None):
        if self.session is None: await self.open()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        for attempt in range(2):
            async with self._rate_lock:
                delay=0.16-(time.monotonic()-self._last_request)
                if delay>0: await asyncio.sleep(delay)
                self._last_request=time.monotonic()
            async with self.session.request(method, self.base_url + path, headers=headers, json=json, params=params) as r:
                if r.status == 204: return None
                try: data = await r.json(content_type=None)
                except Exception: data = {"detail": (await r.text())[:200]}
                if r.status == 429 and attempt==0:
                    await asyncio.sleep(1.0)
                    continue
                if r.status >= 400:
                    detail = data.get("detail") or data.get("hydra:description") or data.get("message") or "provider error"
                    raise MailTmError(r.status, str(detail))
                return data
    async def domains(self):
        data = await self._request("GET", "/domains", params={"page":1})
        return [x["domain"] for x in data.get("hydra:member", []) if x.get("isActive") and not x.get("isPrivate")]
    async def create_account(self, address, password):
        return await self._request("POST", "/accounts", json={"address":address,"password":password})
    async def token(self, address, password):
        data = await self._request("POST", "/token", json={"address":address,"password":password})
        return data["id"], data["token"]
    async def me(self, token): return await self._request("GET", "/me", token=token)
    async def messages(self, token):
        data = await self._request("GET", "/messages", token=token, params={"page":1})
        return data.get("hydra:member", [])
    async def message(self, token, message_id):
        return await self._request("GET", f"/messages/{message_id}", token=token)
    async def delete_account(self, token, account_id):
        return await self._request("DELETE", f"/accounts/{account_id}", token=token)
