import csv
import re
from datetime import datetime, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

import requests

from config import (
    MARKET_API_TIMEOUT,
    TW_CLOSE_API_URL,
    TW_CLOSE_INSTITUTION_API_URL,
    TW_CLOSE_MARGIN_DETAIL_API_URL,
    TW_CLOSE_MARGIN_SUMMARY_API_URL,
    TW_OPEN_API_URL,
    TW_OPEN_TAIFEX_DAY_API_URL,
    TW_OPEN_TAIFEX_NIGHT_API_URL,
    TW_OPEN_TSM_ADR_API_URL,
    TW_OPEN_TWD_USD_API_URL,
)

from Crawler.api_client import fetch_market_api, fetch_market_api_json

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
DEFAULT_TAIFEX_DAY_URL = (
    "https://www.taifex.com.tw/cht/3/futDailyMarketReport"
    "?queryType=2&marketCode=0&commodity_id=TX&queryDate={query_date}"
)
DEFAULT_TAIFEX_NIGHT_URL = (
    "https://www.taifex.com.tw/cht/3/futDailyMarketReport"
    "?queryType=2&marketCode=1&commodity_id=TX&queryDate={query_date}"
)
DEFAULT_STOOQ_TSM_ADR_URL = "https://stooq.com/q/l/?s=tsm.us&i=d"
DEFAULT_STOOQ_TWD_USD_URL = "https://stooq.com/q/l/?s=twdusd&f=sd2t2ohlcvn&e=csv"
DEFAULT_TWSE_INSTITUTION_URL = (
    "https://www.twse.com.tw/rwd/zh/fund/BFI82U?dayDate={date}&type=day&response=json"
)
DEFAULT_TWSE_MARGIN_SUMMARY_URL = (
    "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={date}&selectType=MS&response=json"
)
DEFAULT_TWSE_MARGIN_DETAIL_URL = (
    "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?date={date}&selectType=ALL&response=json"
)


def _build_mock_payload(label):
    # Mock payloads let the notification pipeline be tested before a real market source is connected.
    return {
        "market": label,
        "mode": "mock",
        "index": "TAIEX",
        "value": "21500.25",
        "change": "+120.45",
        "timestamp": "test-run",
    }


def _build_error_payload(label, error):
    return {
        "market": label,
        "error": str(error),
    }


def _roc_date_to_iso(value):
    raw = str(value or "").strip()
    if len(raw) != 7 or not raw.isdigit():
        return raw

    year = int(raw[:3]) + 1911
    month = int(raw[3:5])
    day = int(raw[5:7])
    return f"{year:04d}-{month:02d}-{day:02d}"


def _apply_sign(sign, value):
    sign_text = str(sign or "").strip()
    value_text = str(value or "").strip()
    if not value_text:
        return value_text
    if sign_text == "-" and not value_text.startswith("-"):
        return f"-{value_text}"
    if sign_text == "+" and not value_text.startswith(("+", "-")):
        return f"+{value_text}"
    return value_text


def _is_twse_openapi_url(api_url):
    return isinstance(api_url, str) and "openapi.twse.com.tw" in api_url


def _clean_number_text(value):
    return str(value or "").replace(",", "").replace("%", "").strip()


def _parse_number(value):
    text = _clean_number_text(value)
    if not text or text in {"-", "--"}:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return None


def _format_number(value, digits=2):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return str(value)


def _tw_today():
    return datetime.now(TAIPEI_TZ).date()


def _recent_tw_dates(max_days=7):
    start = _tw_today()
    for offset in range(max_days):
        current = start - timedelta(days=offset)
        yield current.strftime("%Y%m%d"), current.strftime("%Y/%m/%d"), current.isoformat()


def _fetch_text(url):
    response = requests.get(
        url,
        headers={"Accept": "text/html,application/json,text/plain,*/*"},
        timeout=MARKET_API_TIMEOUT,
    )
    response.raise_for_status()
    return response.text


def _extract_html_table_rows(html, marker_text):
    marker_index = html.find(marker_text)
    if marker_index == -1:
        return []

    table_start = html.find("<table", marker_index)
    if table_start == -1:
        return []

    table_end = html.find("</table>", table_start)
    if table_end == -1:
        return []

    table_html = html[table_start:table_end + len("</table>")]
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.S | re.I)
    parsed_rows = []
    for row_html in rows:
        columns = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.S | re.I)
        cleaned = []
        for column in columns:
            text = re.sub(r"<br\s*/?>", " ", column, flags=re.I)
            text = re.sub(r"<[^>]+>", "", text)
            text = re.sub(r"\s+", " ", text).strip()
            cleaned.append(text)
        if cleaned:
            parsed_rows.append(cleaned)
    return parsed_rows


def _fetch_taifex_main_contract_snapshot(day_url_template, night_url_template):
    last_error = None
    for _, query_date, iso_date in _recent_tw_dates():
        try:
            # TAIFEX pages are queried from newest to oldest so weekends / holidays automatically
            # fall back to the latest trading session without needing a separate calendar service.
            day_html = _fetch_text(day_url_template.format(query_date=query_date))
            night_html = _fetch_text(night_url_template.format(query_date=query_date))
            day_rows = _extract_html_table_rows(day_html, "一般交易時段行情表")
            night_rows = _extract_html_table_rows(night_html, "盤後交易時段行情表")

            day_main = next((row for row in day_rows if len(row) >= 13 and row[0] == "TX"), None)
            night_main = next((row for row in night_rows if len(row) >= 10 and row[0] == "TX"), None)
            if day_main and night_main:
                return {
                    "日期": iso_date,
                    "台指夜盤": night_main[5],
                    "市場未平倉期貨": day_main[12],
                    "台指近月日盤收盤": day_main[5],
                    "台指近月夜盤日期": iso_date,
                }
        except Exception as error:
            last_error = error

    if last_error:
        raise last_error
    raise ValueError("No TAIFEX snapshot data found")


def _fetch_stooq_value(url):
    content = _fetch_text(url)
    rows = list(csv.reader(StringIO(content)))
    if not rows:
        raise ValueError("Empty CSV response")

    first_row = rows[0]
    if first_row and first_row[0].upper() == "SYMBOL" and len(rows) > 1:
        first_row = rows[1]

    return first_row


def _fetch_tsm_adr(url):
    row = _fetch_stooq_value(url)
    if len(row) < 7:
        raise ValueError("Unexpected TSM ADR CSV format")
    return row[6]


def _fetch_twd_usd(url):
    row = _fetch_stooq_value(url)
    if len(row) < 7:
        raise ValueError("Unexpected TWD/USD CSV format")
    return row[6]


def _compute_margin_usage_from_detail_rows(rows):
    if not rows:
        raise ValueError("No margin detail rows found")

    # Rates are derived from the dated TWSE detail table so they stay aligned with the same trade
    # date as the institution summary. Using the undated OpenAPI endpoint caused mixed-day records.
    financing_balance = 0
    financing_limit = 0
    short_balance = 0
    short_limit = 0

    for row in rows:
        financing_balance += _parse_number(row[6]) or 0
        financing_limit += _parse_number(row[7]) or 0
        short_balance += _parse_number(row[12]) or 0
        short_limit += _parse_number(row[13]) or 0

    financing_ratio = ""
    short_ratio = ""
    if financing_limit > 0:
        financing_ratio = _format_number(financing_balance / financing_limit * 100, 2)
    if short_limit > 0:
        short_ratio = _format_number(short_balance / short_limit * 100, 2)

    return financing_ratio, short_ratio


def _fetch_twse_margin_usage(detail_url_template, compact_date):
    detail_url = detail_url_template.format(date=compact_date)
    payload = fetch_market_api_json(detail_url)
    if payload.get("stat") != "OK":
        raise ValueError(f"No margin detail data for {compact_date}")

    # Table[0] is the market summary; table[1] is the per-symbol detail we need for usage ratios.
    detail_tables = payload.get("tables", [])
    detail_rows = detail_tables[1].get("data", []) if len(detail_tables) > 1 else []
    return _compute_margin_usage_from_detail_rows(detail_rows)


def _fetch_twse_close_summary(institution_url_template, margin_url_template, margin_detail_url):
    last_error = None
    for compact_date, _, iso_date in _recent_tw_dates():
        try:
            # All close metrics must come from the same trading date. If any provider is missing for
            # that date, keep walking backwards rather than mixing fields from different sessions.
            institution_url = institution_url_template.format(date=compact_date)
            margin_url = margin_url_template.format(date=compact_date)
            institution_payload = fetch_market_api_json(institution_url)
            margin_payload = fetch_market_api_json(margin_url)

            if institution_payload.get("stat") != "OK" or not institution_payload.get("data"):
                raise ValueError(f"No institution data for {compact_date}")
            if margin_payload.get("stat") != "OK":
                raise ValueError(f"No margin data for {compact_date}")

            institution_rows = institution_payload.get("data", [])
            institution_map = {row[0]: row for row in institution_rows if row}

            foreign_net = institution_map.get("外資及陸資(不含外資自營商)", ["", "", "", ""])[3]
            trust_net = institution_map.get("投信", ["", "", "", ""])[3]
            dealer_self = _parse_number(institution_map.get("自營商(自行買賣)", ["", "", "", ""])[3]) or 0
            dealer_hedge = _parse_number(institution_map.get("自營商(避險)", ["", "", "", ""])[3]) or 0
            dealer_net = dealer_self + dealer_hedge

            margin_tables = margin_payload.get("tables", [])
            margin_rows = margin_tables[0].get("data", []) if margin_tables else []
            if not margin_rows:
                raise ValueError(f"No margin rows for {compact_date}")
            margin_map = {row[0]: row for row in margin_rows if row}
            financing_row = margin_map.get("融資(交易單位)")
            short_row = margin_map.get("融券(交易單位)")
            if not financing_row or not short_row:
                raise ValueError(f"Incomplete margin summary rows for {compact_date}")
            financing_ratio, short_ratio = _fetch_twse_margin_usage(margin_detail_url, compact_date)

            return {
                "日期": iso_date,
                "外資": _format_number(_parse_number(foreign_net)),
                "投信": _format_number(_parse_number(trust_net)),
                "自營商": _format_number(dealer_net),
                "融資率": financing_ratio,
                "融券率": short_ratio,
                "三大法人來源": "TWSE_BFI82U",
                "信用交易來源": "TWSE_MI_MARGN",
            }
        except Exception as error:
            last_error = error

    if last_error:
        raise last_error
    raise ValueError("No TWSE close summary data found")


def _build_tw_open_payload(payload, label):
    rows = payload if isinstance(payload, list) else []
    latest = rows[-1] if rows else {}
    first = rows[0] if rows else {}

    return {
        "market": label,
        "開盤時間": first.get("Time", ""),
        "最新時間": latest.get("Time", ""),
        "累計委買筆數": latest.get("AccBidOrders", ""),
        "累計委買張數": latest.get("AccBidVolume", ""),
        "累計委賣筆數": latest.get("AccAskOrders", ""),
        "累計委賣張數": latest.get("AccAskVolume", ""),
        "累計成交筆數": latest.get("AccTransaction", ""),
        "累計成交張數": latest.get("AccTradeVolume", ""),
        "累計成交金額(百萬元)": latest.get("AccTradeValue", ""),
        "source": "TWSE_OPENAPI_MI_5MINS",
    }


def _build_tw_close_payload(payload, label):
    rows = payload if isinstance(payload, list) else []
    row = next(
        (item for item in rows if item.get("指數") == "發行量加權股價指數"),
        rows[0] if rows else {},
    )

    return {
        "market": label,
        "日期": _roc_date_to_iso(row.get("日期", "")),
        "指數": row.get("指數", ""),
        "收盤指數": row.get("收盤指數", ""),
        "漲跌": row.get("漲跌", ""),
        "漲跌點數": _apply_sign(row.get("漲跌", ""), row.get("漲跌點數", "")),
        "漲跌百分比": _apply_sign(row.get("漲跌", ""), row.get("漲跌百分比", "")),
        "特殊處理註記": row.get("特殊處理註記", ""),
        "source": "TWSE_OPENAPI_MI_INDEX",
    }


def _build_tw_open_indicator_payload(label):
    taifex_snapshot = _fetch_taifex_main_contract_snapshot(
        TW_OPEN_TAIFEX_DAY_API_URL or DEFAULT_TAIFEX_DAY_URL,
        TW_OPEN_TAIFEX_NIGHT_API_URL or DEFAULT_TAIFEX_NIGHT_URL,
    )
    tsm_adr = _fetch_tsm_adr(TW_OPEN_TSM_ADR_API_URL or DEFAULT_STOOQ_TSM_ADR_URL)
    twd_usd = _fetch_twd_usd(TW_OPEN_TWD_USD_API_URL or DEFAULT_STOOQ_TWD_USD_URL)

    return {
        "market": label,
        # `日期` is the event day in Taipei time because that is how the Notion open table is used.
        # `資料日期` keeps the underlying market session date visible for audit/debugging.
        "日期": _tw_today().isoformat(),
        "台指夜盤": taifex_snapshot["台指夜盤"],
        "市場未平倉期貨": taifex_snapshot["市場未平倉期貨"],
        "TSMC ADR": tsm_adr,
        "TWD/USD匯率": twd_usd,
        "資料日期": taifex_snapshot["日期"],
        "source": "TAIFEX+STOOQ",
        "台指近月日盤收盤": taifex_snapshot["台指近月日盤收盤"],
        "台指近月夜盤日期": taifex_snapshot["台指近月夜盤日期"],
    }


def _build_tw_close_indicator_payload(label):
    close_summary = _fetch_twse_close_summary(
        TW_CLOSE_INSTITUTION_API_URL or DEFAULT_TWSE_INSTITUTION_URL,
        TW_CLOSE_MARGIN_SUMMARY_API_URL or DEFAULT_TWSE_MARGIN_SUMMARY_URL,
        TW_CLOSE_MARGIN_DETAIL_API_URL or DEFAULT_TWSE_MARGIN_DETAIL_URL,
    )

    return {
        "market": label,
        **close_summary,
        "source": "TWSE_BFI82U+MI_MARGN",
    }


def tw_open_crawler(api_url=None, headers=None, params=None):
    target_url = api_url or TW_OPEN_API_URL
    if not target_url:
        return _build_mock_payload("TW_OPEN")

    try:
        if _is_twse_openapi_url(target_url):
            open_indicator_payload = _build_tw_open_indicator_payload("TW_OPEN")
            payload = fetch_market_api_json(
                target_url,
                headers=headers,
                params=params,
            )
            # Merge the live TWSE open tape after the indicator snapshot so the final payload carries
            # both the human-facing table fields and the raw execution context we may need later.
            open_indicator_payload.update(_build_tw_open_payload(payload, "TW_OPEN"))
            open_indicator_payload["source"] = "TWSE_OPENAPI_MI_5MINS+TAIFEX+STOOQ"
            return open_indicator_payload

        return fetch_market_api(
            target_url,
            headers=headers,
            params=params,
        )
    except Exception as error:
        return _build_error_payload("TW_OPEN", error)


def tw_close_crawler(api_url=None, headers=None, params=None):
    target_url = api_url or TW_CLOSE_API_URL
    if not target_url:
        return _build_mock_payload("TW_CLOSE")

    try:
        if _is_twse_openapi_url(target_url):
            close_indicator_payload = _build_tw_close_indicator_payload("TW_CLOSE")
            payload = fetch_market_api_json(
                target_url,
                headers=headers,
                params=params,
            )
            # Close data combines summary indicators with the official TWSE index close for the same row.
            close_indicator_payload.update(_build_tw_close_payload(payload, "TW_CLOSE"))
            close_indicator_payload["source"] = "TWSE_OPENAPI_MI_INDEX+TWSE_BFI82U+TWSE_MI_MARGN"
            return close_indicator_payload

        return fetch_market_api(
            target_url,
            headers=headers,
            params=params,
        )
    except Exception as error:
        return _build_error_payload("TW_CLOSE", error)
