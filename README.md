# Get Entra ID Token

呼叫被保護的 API 前，要先向 Entra ID（aocc-ie）取得 token。
加上裝飾器 `@get_access_token`，token 的取得、更新、連線池都自動處理。

## 1. 複製

| 從 | 複製什麼 | 貼到 |
|---|---|---|
| 本專案 `src/main.py` | `import asyncio` 到 `get_access_token = _EntraId()` 那一行（`# ---- 使用範例` 之前） | 你的專案 `src/entraid_client.py` |
| 本專案 `env/.env.example` | 整個檔案，改名為 `.env` | 你的專案 `env/.env` |

```
你的專案/
├── env/.env                 ← 填入設定
└── src/main.py    ← 貼上程式
```

程式會往上兩層找 `env/.env`，所以上面的位置不能放錯。放在別處的話，改 `_EntraId.__init__` 裡的 `load_dotenv(...)`，或直接用同名的系統環境變數。

## 2. 安裝套件（Python 3.10+）

```
pip install httpx python-dotenv
```

## 3. 填 `env/.env`

| 變數 | 值 |
|---|---|
| `GRANT_TYPE` | `client_credentials` |
| `TENANT_ID` | `301f59c4-c269-4a66-8a8c-f5daab211fa3` |
| `CLIENT_ID` | `b8927506-e4f5-4b3e-a0af-ffa6971763fe` |
| `CLIENT_SECRET` | 向 aocc-ie 負責人索取。**機密，不要寫進程式碼，也不要 commit** |

## 4. 使用

寫一個函式，加上 `@get_access_token`。函式要接受 `client=`、`headers=`（由裝飾器帶入，`headers` 已含 `Authorization`），並回傳 `httpx.Response`：

```python
from entraid_client import get_access_token

@get_access_token(cache_ttl=30)      # GET 可選填：成功的回應快取 30 秒
async def get_users(url, *, client, headers):
    return await client.get(url, headers=headers)

@get_access_token                    # POST 等寫入請求：不要設 cache_ttl
async def create_user(url, *, client, headers, **kwargs):
    return await client.post(url, headers=headers, **kwargs)

r = await get_users("https://你的API網址")
await get_access_token.close()       # 程式結束前，關閉連線池
```

FastAPI 的話，關閉連線池放在 `lifespan`：

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI

@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await get_access_token.close()

app = FastAPI(lifespan=lifespan)
```

## 範例

填好 `env/.env`（另加 `PROTECTED_API_URL`）後，執行 `python src/main.py`。
