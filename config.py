import os

from dotenv import load_dotenv

# Local runs read from `.env`; CI injects the same keys through workflow env/secrets.
load_dotenv()


def _int_env(name, default):
    # Keep numeric env parsing forgiving so an empty or invalid value does not break startup.
    raw = os.getenv(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


DISCORD_WEBHOOK = os.getenv("DISCORD_WEBHOOK")
DISCORD_WEBHOOK_US = os.getenv("DISCORD_WEBHOOK_US")
DISCORD_WEBHOOK_TW = os.getenv("DISCORD_WEBHOOK_TW")

NOTION_API_KEY = os.getenv("NOTION_API_KEY")
NOTION_DATABASE_ID = os.getenv("NOTION_DATABASE_ID")
NOTION_DATABASE_ID_US = os.getenv("NOTION_DATABASE_ID_US")
NOTION_DATABASE_ID_TW = os.getenv("NOTION_DATABASE_ID_TW")
NOTION_DATABASE_ID_US_OPEN = os.getenv("NOTION_DATABASE_ID_US_OPEN")
NOTION_DATABASE_ID_US_CLOSE = os.getenv("NOTION_DATABASE_ID_US_CLOSE")
NOTION_DATABASE_ID_TW_OPEN = os.getenv("NOTION_DATABASE_ID_TW_OPEN")
NOTION_DATABASE_ID_TW_CLOSE = os.getenv("NOTION_DATABASE_ID_TW_CLOSE")

TW_OPEN_API_URL = os.getenv("TW_OPEN_API_URL")
TW_CLOSE_API_URL = os.getenv("TW_CLOSE_API_URL")
US_OPEN_API_URL = os.getenv("US_OPEN_API_URL")
US_CLOSE_API_URL = os.getenv("US_CLOSE_API_URL")
TW_OPEN_TAIFEX_DAY_API_URL = os.getenv("TW_OPEN_TAIFEX_DAY_API_URL")
TW_OPEN_TAIFEX_NIGHT_API_URL = os.getenv("TW_OPEN_TAIFEX_NIGHT_API_URL")
TW_OPEN_TSM_ADR_API_URL = os.getenv("TW_OPEN_TSM_ADR_API_URL")
TW_OPEN_TWD_USD_API_URL = os.getenv("TW_OPEN_TWD_USD_API_URL")
TW_CLOSE_INSTITUTION_API_URL = os.getenv("TW_CLOSE_INSTITUTION_API_URL")
TW_CLOSE_MARGIN_SUMMARY_API_URL = os.getenv("TW_CLOSE_MARGIN_SUMMARY_API_URL")
TW_CLOSE_MARGIN_DETAIL_API_URL = os.getenv("TW_CLOSE_MARGIN_DETAIL_API_URL")
FMP_API_KEY = os.getenv("FMP_API_KEY")
US_TREASURY_API_URL = os.getenv("US_TREASURY_API_URL")
US_STOOQ_BASE_URL = os.getenv("US_STOOQ_BASE_URL")
US_CBOE_VIX_CSV_URL = os.getenv("US_CBOE_VIX_CSV_URL")
US_CBOE_MARKET_STATS_URL = os.getenv("US_CBOE_MARKET_STATS_URL")

MARKET_API_KEY = os.getenv("MARKET_API_KEY")
MARKET_API_AUTH_HEADER = os.getenv("MARKET_API_AUTH_HEADER", "Authorization")
MARKET_API_TIMEOUT = _int_env("MARKET_API_TIMEOUT", 10)
