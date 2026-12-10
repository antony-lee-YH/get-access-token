"""
main.py — 裝飾器 get_access_token：自動向 Entra ID (aocc-ie) 取 token 並呼叫被保護的 API。

自動處理：token 快取與更新、連線池

用法（函式須接受 client=、headers=，並回傳 httpx.Response）：
    @get_access_token(cache_ttl=30)
    async def get_users(url, *, client, headers):
        return await client.get(url, headers=headers)

    r = await get_users("https://...")
    await get_access_token.close()   # 程式結束前關閉連線池

執行前：pip install -r requirements.txt；複製 env/.env.example 成 env/.env 並填入 CLIENT_SECRET。
"""

import asyncio
import functools
import os
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv


class _EntraId:
    """所有狀態（token、連線池、設定）都收在這裡，對外只用 get_access_token 這個實例。"""

    EARLY_REFRESH_SEC = 300   # 到期前 5 分鐘就重新取得 token

    def __init__(self):
        # 載入 env/.env（已經設好的系統環境變數優先，不會被 .env 蓋掉）
        load_dotenv(Path(__file__).resolve().parent.parent / "env" / ".env")
        self._lock = asyncio.Lock()   # 同時多個請求時，只讓一個去換 token，其他的等它換好後共用
        self._token = None
        self._expires_at = 0.0
        self._clients: dict[str, httpx.AsyncClient] = {}   # 連線池，用到才建立

    # ------------------------------------------------------------ 連線池

    def _shared_client(self, name: str, timeout: float) -> httpx.AsyncClient:
        client = self._clients.get(name)
        if client is None or client.is_closed:
            client = self._clients[name] = httpx.AsyncClient(
                timeout=timeout,
                limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
            )
        return client

    async def close(self) -> None:
        """關閉所有連線池。程式結束前呼叫一次。"""
        for client in self._clients.values():
            await client.aclose()
        self._clients.clear()

    # ------------------------------------------------------------ 取得 token

    async def _get_token(self, force_refresh: bool = False) -> str:
        """回傳有效的 access_token。"""
        async with self._lock:
            if not (force_refresh or self._token is None
                    or time.time() >= self._expires_at - self.EARLY_REFRESH_SEC):
                return self._token   # 快取還有效，直接用

            # Step 1. 從 env/.env 讀設定
            grant_type = os.environ.get("GRANT_TYPE")      # 固定值
            tenant_id = os.environ.get("TENANT_ID")        # 公司的 Entra ID 租用戶
            client_id = os.environ.get("CLIENT_ID")        # aocc-ie 的應用程式（用戶端）識別碼
            client_secret = os.environ.get("CLIENT_SECRET")
            if not (grant_type and tenant_id and client_id and client_secret):
                raise RuntimeError("請在 env/.env 設定 GRANT_TYPE、TENANT_ID、CLIENT_ID、CLIENT_SECRET（範本見 env/.env.example）")

            # Step 2. POST 到 Entra ID，Body 為 x-www-form-urlencoded（httpx 用 data= 就是這個格式）
            resp = await self._shared_client("token", 30).post(
                f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token",
                data={
                    "grant_type": grant_type,
                    "client_id": client_id,
                    "client_secret": client_secret,
                    "scope": f"api://{client_id}/.default",
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"取得 token 失敗 ({resp.status_code}): {resp.text}")

            # Step 3. 回應裡的 access_token 就是 token；expires_in 是有效秒數（約 1 小時）
            body = resp.json()
            self._token = body["access_token"]
            self._expires_at = time.time() + int(body["expires_in"])
            return self._token

    # ------------------------------------------------------------ 裝飾器

    def __call__(self, func=None, *, cache_ttl: float = 0):
        """@get_access_token 或 @get_access_token(cache_ttl=30)。"""
        if func is None:                       # 有帶括號：@get_access_token(cache_ttl=30)
            return lambda f: self(f, cache_ttl=cache_ttl)

        store = {}   # 這個函式自己的回應快取：{key: (到期時間, response)}

        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            extra_headers = kwargs.pop("headers", None) or {}
            client = kwargs.pop("client", None) or self._shared_client("api", 60)

            # 快取：同一個函式、同樣的參數，視為同一個請求
            key = (repr(args), repr(sorted(kwargs.items())))
            if cache_ttl > 0:
                hit = store.get(key)
                if hit and hit[0] > time.time():
                    return hit[1]

            # 第 1 回合用快取的 token；回 401 就第 2 回合強制換新 token 再試一次
            resp = None
            for force_refresh in (False, True):
                token = await self._get_token(force_refresh)
                headers = {**extra_headers, "Authorization": f"Bearer {token}"}
                resp = await func(*args, client=client, headers=headers, **kwargs)
                if resp.status_code != 401:
                    break

            if cache_ttl > 0 and resp.is_success:
                store[key] = (time.time() + cache_ttl, resp)
            return resp

        return wrapper


get_access_token = _EntraId()


# ---------------------------------------------------------------- 使用範例

@get_access_token(cache_ttl=30)   # GET：30 秒內同樣的請求只會真的打一次（POST 等寫入請求不要設 cache_ttl）
async def get_protected_api(url, *, client, headers, **kwargs):
    return await client.get(url, headers=headers, **kwargs)


async def main():
    # 要打你自己的服務，把 env/.env 的 PROTECTED_API_URL 換掉就好，其他都不用改。
    protected_api_url = os.environ["PROTECTED_API_URL"]

    try:
        r = await get_protected_api(protected_api_url)
        print(r.status_code)
        print(r.text)
    finally:
        await get_access_token.close()   # 程式結束前關閉連線池


if __name__ == "__main__":
    asyncio.run(main())
