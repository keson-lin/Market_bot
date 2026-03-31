# Market_Bot

`Market_Bot` 會在指定市場時段抓取台股 / 美股資料，通過基本欄位驗證後，再發送到 Discord 與 Notion。

目前支援：

- 台股 / 美股分時段執行
- Discord 依市場自動分流 webhook
- Notion 依市場或開收盤自動分流資料庫
- Notion 依資料庫 schema 自動映射欄位
- GitHub Actions 排程執行
- 本機以 `.env` 管理設定

## 專案結構

```text
Market_Bot/
├─ Crawler/
├─ notifier/
├─ utils/
├─ tests/
├─ .github/workflows/ci.yml
├─ .github/workflows/market.yml
├─ config.py
├─ main.py
├─ .env.example
└─ requirements.txt
```

## 執行流程

1. `main.py` 透過 `utils/time_utils.py` 判斷目前事件。
2. 對應 crawler 回傳 `dict` 格式資料。
3. 主流程先檢查錯誤 payload 與必要欄位。
4. 驗證通過後，資料會送往 Discord 與 Notion。
5. 若任一通知失敗，整個 job 會標記失敗。

## 資料來源

### 台股

- 開盤主來源：TWSE OpenAPI `MI_5MINS`
- 開盤補值：TAIFEX、Stooq `TSM ADR`、Stooq `TWD/USD`
- 收盤主來源：TWSE OpenAPI `MI_INDEX`
- 收盤補值：TWSE `BFI82U`、TWSE `MI_MARGN`

### 美股

- 主來源：FMP
- 補值來源：Stooq
- 補值來源：CBOE

## 日期欄位

- `日期`：這次通知歸屬的事件日期
- `資料日期`：外部來源實際資料日期

## 本機啟動

```bash
cd Market_Bot
python -m pip install -r requirements.txt
cp .env.example .env
```

## 環境變數

所有可用欄位都在 [.env.example](/Users/jostalin/Documents/workspace/Market_Bot/.env.example)。

### Discord

單一 webhook：

```env
DISCORD_WEBHOOK=https://discord.com/api/webhooks/...
```

分流 webhook：

```env
DISCORD_WEBHOOK_US=https://discord.com/api/webhooks/...
DISCORD_WEBHOOK_TW=https://discord.com/api/webhooks/...
```

路由優先順序：

- `US_*` 事件優先使用 `DISCORD_WEBHOOK_US`
- `TW_*` 事件優先使用 `DISCORD_WEBHOOK_TW`
- 未設定時回退到 `DISCORD_WEBHOOK`

### Notion

最少需要：

```env
NOTION_API_KEY=secret_xxxxx
NOTION_DATABASE_ID=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

如果要依市場分流：

```env
NOTION_DATABASE_ID_US=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
NOTION_DATABASE_ID_TW=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

如果要依開盤 / 收盤再細分：

```env
NOTION_DATABASE_ID_US_OPEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
NOTION_DATABASE_ID_US_CLOSE=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
NOTION_DATABASE_ID_TW_OPEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
NOTION_DATABASE_ID_TW_CLOSE=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

路由優先順序：

- `US_OPEN` → `NOTION_DATABASE_ID_US_OPEN` → `NOTION_DATABASE_ID_US` → `NOTION_DATABASE_ID`
- `US_CLOSE` → `NOTION_DATABASE_ID_US_CLOSE` → `NOTION_DATABASE_ID_US` → `NOTION_DATABASE_ID`
- `TW_OPEN` → `NOTION_DATABASE_ID_TW_OPEN` → `NOTION_DATABASE_ID_TW` → `NOTION_DATABASE_ID`
- `TW_CLOSE` → `NOTION_DATABASE_ID_TW_CLOSE` → `NOTION_DATABASE_ID_TW` → `NOTION_DATABASE_ID`

Notion `database_id` 是資料庫網址路徑那段，不是 `v=` 後面的 view id。

### 市場資料 API

常用欄位如下：

```env
TW_OPEN_API_URL=
TW_CLOSE_API_URL=
TW_OPEN_TAIFEX_DAY_API_URL=
TW_OPEN_TAIFEX_NIGHT_API_URL=
TW_OPEN_TSM_ADR_API_URL=
TW_OPEN_TWD_USD_API_URL=
TW_CLOSE_INSTITUTION_API_URL=
TW_CLOSE_MARGIN_SUMMARY_API_URL=
TW_CLOSE_MARGIN_DETAIL_API_URL=

FMP_API_KEY=
US_OPEN_API_URL=
US_CLOSE_API_URL=
US_TREASURY_API_URL=
US_STOOQ_BASE_URL=
US_CBOE_VIX_CSV_URL=
US_CBOE_MARKET_STATS_URL=

MARKET_API_KEY=
MARKET_API_AUTH_HEADER=Authorization
MARKET_API_TIMEOUT=10
```

如果主 API URL 沒設定，crawler 會回傳 mock 資料，`main.py` 會跳過正式通知。

## GitHub Actions

排程定義在 [.github/workflows/market.yml](/Users/jostalin/Documents/workspace/Market_Bot/.github/workflows/market.yml)。

目前排程：

- 台股開盤：週一到週五 `01:00 UTC`
- 台股收盤：週一到週五 `05:30 UTC`
- 美股開盤：週一到週五 `13:30 UTC` 與 `14:30 UTC`
- 美股收盤：週一到週五 `20:00 UTC` 與 `21:00 UTC`

美股使用兩組 cron 是為了兼容美東夏令時間與冬令時間。

CI 定義在 [.github/workflows/ci.yml](/Users/jostalin/Documents/workspace/Market_Bot/.github/workflows/ci.yml)：

- `push` / `pull_request` 只跑測試，不發送通知
- `schedule` / `workflow_dispatch` 會跑測試後再執行 crawler

## GitHub Secrets 清單

### 必填

- `NOTION_API_KEY`
- 至少一個 Notion database id：
- `NOTION_DATABASE_ID` 或任一 `NOTION_DATABASE_ID_US*` / `NOTION_DATABASE_ID_TW*`
- 至少一個 Discord webhook：
- `DISCORD_WEBHOOK` 或 `DISCORD_WEBHOOK_US` / `DISCORD_WEBHOOK_TW`
- `TW_OPEN_API_URL`
- `TW_CLOSE_API_URL`
- `US_OPEN_API_URL`
- `US_CLOSE_API_URL`

### 建議填

- `TW_OPEN_TAIFEX_DAY_API_URL`
- `TW_OPEN_TAIFEX_NIGHT_API_URL`
- `TW_OPEN_TSM_ADR_API_URL`
- `TW_OPEN_TWD_USD_API_URL`
- `TW_CLOSE_INSTITUTION_API_URL`
- `TW_CLOSE_MARGIN_SUMMARY_API_URL`
- `TW_CLOSE_MARGIN_DETAIL_API_URL`
- `FMP_API_KEY`
- `US_TREASURY_API_URL`
- `US_STOOQ_BASE_URL`
- `US_CBOE_VIX_CSV_URL`
- `US_CBOE_MARKET_STATS_URL`

### 選填

- `DISCORD_WEBHOOK_US`
- `DISCORD_WEBHOOK_TW`
- `NOTION_DATABASE_ID`
- `NOTION_DATABASE_ID_US`
- `NOTION_DATABASE_ID_TW`
- `NOTION_DATABASE_ID_US_OPEN`
- `NOTION_DATABASE_ID_US_CLOSE`
- `NOTION_DATABASE_ID_TW_OPEN`
- `NOTION_DATABASE_ID_TW_CLOSE`
- `MARKET_API_KEY`
- `MARKET_API_AUTH_HEADER`
- `MARKET_API_TIMEOUT`

## 建議部署前檢查

1. 確認 `.env` 沒有被提交，只有 `.env.example` 進版控。
2. 確認 GitHub repository secrets 已補齊。
3. 本機先跑：

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

4. 需要時手動測一次：

```bash
python main.py
```

## 本機測試

單跑 smoke tests：

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
```

直接測單一 crawler：

```bash
python - <<'PY'
from Crawler.US_Market_Bot import us_open_crawler
print(us_open_crawler())
PY
```

直接測通知：

```bash
python - <<'PY'
from notifier.discord import send_discord
from notifier.notion import send_notion

data = {
    "market": "US_OPEN",
    "日期": "2026-03-27",
    "DXY": "100.16",
    "SP500\"F\"": "6368.5",
    "US100\"F\"": "23132.75",
    "US30\"F\"": "45116",
    "VIX": "31.05",
}

send_discord("美股測試", data)
send_notion("美股測試", data)
PY
```

## 注意事項

- Notion integration 必須有資料庫權限。
- Discord webhook 必須是完整 HTTPS URL。
- 若 crawler 回傳 mock 資料，正式通知會被跳過。
- 若 crawler 回傳錯誤 payload 或缺少必要欄位，job 會直接失敗。
- Notion 無法映射的欄位會保留在 page 內容中，方便除錯。
