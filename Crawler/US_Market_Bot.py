import csv
import re
from datetime import datetime
from io import StringIO
from zoneinfo import ZoneInfo

from config import (
    FMP_API_KEY,
    MARKET_API_TIMEOUT,
    US_CBOE_MARKET_STATS_URL,
    US_CBOE_VIX_CSV_URL,
    US_CLOSE_API_URL,
    US_OPEN_API_URL,
    US_STOOQ_BASE_URL,
    US_TREASURY_API_URL,
)

import requests

from Crawler.api_client import fetch_market_api

NEW_YORK_TZ = ZoneInfo("America/New_York")
FMP_QUOTE_URL = "https://financialmodelingprep.com/stable/quote"
FMP_TREASURY_URL = "https://financialmodelingprep.com/stable/treasury-rates"
STOOQ_BASE_URL = "https://stooq.com/q/l/?s={symbol}&i=d"
CBOE_VIX_CSV_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
CBOE_MARKET_STATS_URL = "https://www.cboe.com/us/options/market_statistics/market/"
US_STOCK_SYMBOLS = {
    "AMD": "AMD",
    "APPLE": "AAPL",
    "AMAZN": "AMZN",
    "META": "META",
    "MICROSOFT": "MSFT",
    "NVDIA": "NVDA",
    "TESLA": "TSLA",
}
US_OPEN_SYMBOLS = {"TSMC ADR": "TSM"}
US_STOOQ_OPEN_SYMBOLS = {
    "DXY": "dx.f",
    'SP500"F"': "es.f",
    'US100"F"': "nq.f",
    'US30"F"': "ym.f",
    "原油價格": "cl.f",
    "黃金價格": "gc.f",
}
US_STOOQ_CLOSE_SYMBOLS = {
    "SP500": "^spx",
    "US100": "^ndq",
    "US30": "^dji",
    "SOX": "soxx.us",
    "美股期貨": "es.f",
}


def _build_mock_payload(label):
    # Mock payloads let the notification pipeline be tested before a real market source is connected.
    return {
        "market": label,
        "mode": "mock",
        "SP500": "5780.42",
        "NASDAQ": "18250.33",
        "VIX": "14.82",
        "timestamp": "test-run",
    }


def _build_error_payload(label, error):
    return {
        "market": label,
        "error": str(error),
    }


def _is_fmp_url(api_url):
    return isinstance(api_url, str) and "financialmodelingprep.com" in api_url


def _today_ny():
    return datetime.now(NEW_YORK_TZ).date()


def _fmp_get_json(url, params=None):
    request_params = dict(params or {})
    if FMP_API_KEY:
        request_params["apikey"] = FMP_API_KEY

    response = requests.get(
        url,
        params=request_params,
        timeout=MARKET_API_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def _fetch_fmp_quote(symbol):
    payload = _fmp_get_json(FMP_QUOTE_URL, {"symbol": symbol})
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return None

    first = payload[0]
    if "price" not in first:
        return None
    return first


def _quote_date_from_timestamp(quote):
    # FMP quote timestamps are market-time aware and are the best date source for the symbols it covers.
    timestamp = quote.get("timestamp") if quote else None
    if not timestamp:
        return ""
    return datetime.fromtimestamp(timestamp, NEW_YORK_TZ).date().isoformat()


def _fetch_treasury_snapshot():
    payload = _fmp_get_json(US_TREASURY_API_URL or FMP_TREASURY_URL)
    if not isinstance(payload, list) or not payload:
        return {}
    return payload[0]


def _fetch_text(url):
    response = requests.get(url, timeout=MARKET_API_TIMEOUT)
    response.raise_for_status()
    return response.text


def _fetch_stooq_quote(symbol):
    url = (US_STOOQ_BASE_URL or STOOQ_BASE_URL).format(symbol=symbol)
    content = _fetch_text(url).strip()
    if not content:
        return None

    row = next(csv.reader(StringIO(content)), None)
    if not row or len(row) < 7:
        return None
    if row[1] == "N/D":
        return None

    raw_date = row[1]
    normalized_date = raw_date
    if len(raw_date) == 8 and raw_date.isdigit():
        normalized_date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}"

    return {
        "symbol": row[0],
        "date": normalized_date,
        "time": row[2],
        "open": row[3],
        "high": row[4],
        "low": row[5],
        "close": row[6],
        "volume": row[7] if len(row) > 7 else "",
    }


def _fetch_vix_value():
    content = _fetch_text(US_CBOE_VIX_CSV_URL or CBOE_VIX_CSV_URL)
    rows = list(csv.DictReader(StringIO(content)))
    if not rows:
        return "", ""
    last_row = rows[-1]
    return last_row.get("CLOSE", ""), datetime.strptime(last_row["DATE"], "%m/%d/%Y").date().isoformat()


def _extract_latest_pc_ratio(section_title, html):
    pattern = rf"<h3>{re.escape(section_title)}</h3>\s*<table.*?<tbody>(.*?)</tbody>"
    match = re.search(pattern, html, flags=re.S | re.I)
    if not match:
        return ""

    rows = re.findall(r"<tr>(.*?)</tr>", match.group(1), flags=re.S | re.I)
    if not rows:
        return ""

    last_row = rows[-1]
    cells = re.findall(r"<td>(.*?)</td>", last_row, flags=re.S | re.I)
    if len(cells) < 5:
        return ""

    return re.sub(r"<[^>]+>", "", cells[4]).strip()


def _fetch_pc_ratios():
    # CBOE does not expose the ratios in the same way as FMP, so we scrape the published market
    # statistics table and keep this isolated in one helper for easier future replacement.
    html = _fetch_text(US_CBOE_MARKET_STATS_URL or CBOE_MARKET_STATS_URL)
    return {
        "Put/Call Ratio": _extract_latest_pc_ratio("Total", html),
        "Index PCR": _extract_latest_pc_ratio("Index Options", html),
        "Equity PCR": _extract_latest_pc_ratio("Equity Options", html),
    }


def _safe_fetch(fetcher, *args):
    try:
        return fetcher(*args)
    except Exception:
        return None


def _first_non_empty(*values):
    # Sources do not always update at the same moment. Use a deterministic precedence order so the
    # payload still carries one canonical source-date for troubleshooting.
    for value in values:
        if value:
            return value
    return ""


def _build_us_open_payload():
    session_date = _today_ny().isoformat()
    payload = {
        "market": "US_OPEN",
        # `日期` is the event day used by downstream tables. `資料日期` below records the actual
        # source session date chosen from the available providers.
        "日期": session_date,
        "DXY": "",
        "Equity PCR": "",
        "Index PCR": "",
        "MOVE(美債波動)": "",
        "Put/Call Ratio": "",
        'SP500"F"': "",
        'US100"F"': "",
        'US30"F"': "",
        "VIX": "",
        "原油價格": "",
        "黃金價格": "",
        "source": "FMP+STOOQ+CBOE",
    }

    fmp_dates = []
    for label, symbol in US_OPEN_SYMBOLS.items():
        quote = _fetch_fmp_quote(symbol)
        payload[label] = str(quote.get("price")) if quote else ""
        quote_date = _quote_date_from_timestamp(quote) if quote else ""
        if quote_date:
            fmp_dates.append(quote_date)

    stooq_dates = []
    for label, symbol in US_STOOQ_OPEN_SYMBOLS.items():
        quote = _safe_fetch(_fetch_stooq_quote, symbol)
        payload[label] = quote.get("close", "") if quote else ""
        if quote and quote.get("date"):
            stooq_dates.append(quote["date"])

    treasury = _fetch_treasury_snapshot()
    treasury_date = treasury.get("date", "")

    pc_ratios = _safe_fetch(_fetch_pc_ratios) or {}
    payload["Put/Call Ratio"] = pc_ratios.get("Put/Call Ratio", "")
    payload["Index PCR"] = pc_ratios.get("Index PCR", "")
    payload["Equity PCR"] = pc_ratios.get("Equity PCR", "")

    vix_data = _safe_fetch(_fetch_vix_value)
    if vix_data:
        payload["VIX"] = vix_data[0]
    payload["資料日期"] = _first_non_empty(
        session_date,
        stooq_dates[0] if stooq_dates else "",
        fmp_dates[0] if fmp_dates else "",
        treasury_date,
        vix_data[1] if vix_data else "",
    )

    return payload


def _build_us_close_payload():
    session_date = _today_ny().isoformat()
    payload = {
        "market": "US_CLOSE",
        # Keep the event day stable for routing, and expose the provider-backed session date separately.
        "日期": session_date,
        "AMD": "",
        "APPLE": "",
        "AMAZN": "",
        "META": "",
        "MICROSOFT": "",
        "NVDIA": "",
        "SOX": "",
        "SP500": "",
        "TESLA": "",
        "US100": "",
        "US30": "",
        "VIX": "",
        "美債10Y": "",
        "美債2Y": "",
        "美股期貨": "",
        "source": "FMP+STOOQ+CBOE",
    }

    fmp_dates = []
    for label, symbol in US_STOCK_SYMBOLS.items():
        quote = _fetch_fmp_quote(symbol)
        payload[label] = str(quote.get("price")) if quote else ""
        quote_date = _quote_date_from_timestamp(quote) if quote else ""
        if quote_date:
            fmp_dates.append(quote_date)

    treasury = _fetch_treasury_snapshot()
    treasury_date = treasury.get("date", "")
    if "year10" in treasury:
        payload["美債10Y"] = str(treasury["year10"])
    if "year2" in treasury:
        payload["美債2Y"] = str(treasury["year2"])

    stooq_dates = []
    for label, symbol in US_STOOQ_CLOSE_SYMBOLS.items():
        quote = _safe_fetch(_fetch_stooq_quote, symbol)
        payload[label] = quote.get("close", "") if quote else ""
        if quote and quote.get("date"):
            stooq_dates.append(quote["date"])

    vix_data = _safe_fetch(_fetch_vix_value)
    if vix_data:
        payload["VIX"] = vix_data[0]
    payload["資料日期"] = _first_non_empty(
        stooq_dates[0] if stooq_dates else "",
        fmp_dates[0] if fmp_dates else "",
        treasury_date,
        vix_data[1] if vix_data else "",
        session_date,
    )

    return payload


def us_open_crawler(api_url=None, headers=None, params=None):
    target_url = api_url or US_OPEN_API_URL
    if not target_url:
        return _build_mock_payload("US_OPEN")

    try:
        if _is_fmp_url(target_url):
            return _build_us_open_payload()

        return fetch_market_api(
            target_url,
            headers=headers,
            params=params,
        )
    except Exception as error:
        return _build_error_payload("US_OPEN", error)


def us_close_crawler(api_url=None, headers=None, params=None):
    target_url = api_url or US_CLOSE_API_URL
    if not target_url:
        return _build_mock_payload("US_CLOSE")

    try:
        if _is_fmp_url(target_url):
            return _build_us_close_payload()

        return fetch_market_api(
            target_url,
            headers=headers,
            params=params,
        )
    except Exception as error:
        return _build_error_payload("US_CLOSE", error)
