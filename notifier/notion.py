import os
import re
from importlib import import_module

import requests

NOTION_API_URL = "https://api.notion.com/v1/pages"
NOTION_DATABASE_API_URL = "https://api.notion.com/v1/databases"
NOTION_VERSION = "2022-06-28"
NOTION_API_TIMEOUT = 10
NOTION_TEXT_LIMIT = 1800
DATE_PROPERTY_CANDIDATES = ("日期", "date", "Date")
PROPERTY_ALIASES = {
    "YWD/USD匯率": ("YWD/USD匯率", "TWD/USD匯率", "USD/TWD", "匯率"),
    "融卷率": ("融卷率", "融券率"),
    "外資": ("外資", "外資買賣超"),
    "投信": ("投信", "投信買賣超"),
    "自營商": ("自營商", "自營商買賣超"),
    "AMAZN": ("AMAZN", "AMZN"),
    "APPLE": ("APPLE", "AAPL"),
    "MICROSOFT": ("MICROSOFT", "MSFT"),
    "NVDIA": ("NVDIA", "NVDA"),
}


def _load_notion_config():
    config = import_module("config")
    api_key = getattr(config, "NOTION_API_KEY", None) or os.getenv("NOTION_API_KEY")

    if not api_key:
        raise ValueError("NOTION_API_KEY is not configured")

    return api_key


def _select_database_id(data):
    config = import_module("config")
    market = ""
    if isinstance(data, dict):
        market = str(data.get("market", "")).upper()

    # Match the Discord routing strategy so TW/US records can live in separate databases.
    # Prefer more specific OPEN/CLOSE databases when configured, then fall back to per‑market,
    # and finally to the shared NOTION_DATABASE_ID.
    if market == "US_OPEN":
        database_id = getattr(config, "NOTION_DATABASE_ID_US_OPEN", None) or os.getenv("NOTION_DATABASE_ID_US_OPEN")
        if database_id:
            return database_id

    if market == "US_CLOSE":
        database_id = getattr(config, "NOTION_DATABASE_ID_US_CLOSE", None) or os.getenv("NOTION_DATABASE_ID_US_CLOSE")
        if database_id:
            return database_id

    if market == "TW_OPEN":
        database_id = getattr(config, "NOTION_DATABASE_ID_TW_OPEN", None) or os.getenv("NOTION_DATABASE_ID_TW_OPEN")
        if database_id:
            return database_id

    if market == "TW_CLOSE":
        database_id = getattr(config, "NOTION_DATABASE_ID_TW_CLOSE", None) or os.getenv("NOTION_DATABASE_ID_TW_CLOSE")
        if database_id:
            return database_id

    if market.startswith("US"):
        database_id = getattr(config, "NOTION_DATABASE_ID_US", None) or os.getenv("NOTION_DATABASE_ID_US")
        if database_id:
            return database_id

    if market.startswith("TW"):
        database_id = getattr(config, "NOTION_DATABASE_ID_TW", None) or os.getenv("NOTION_DATABASE_ID_TW")
        if database_id:
            return database_id

    return getattr(config, "NOTION_DATABASE_ID", None) or os.getenv("NOTION_DATABASE_ID")


def _load_database_id(data):
    database_id = _select_database_id(data)
    if not database_id:
        raise ValueError("Notion database id is not configured")
    return database_id


def _build_headers(api_key):
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_VERSION,
    }


def _normalize_text(value):
    return str(value).replace("\r\n", "\n").replace("\r", "\n")


def _fetch_database_schema(database_id, headers):
    # Read the live database schema so renaming columns in Notion does not break inserts.
    response = requests.get(
        f"{NOTION_DATABASE_API_URL}/{database_id}",
        headers=headers,
        timeout=NOTION_API_TIMEOUT,
    )
    response.raise_for_status()
    return response.json()


def _get_title_property_name(database_schema):
    properties = database_schema.get("properties", {})
    title_property_name = next(
        (name for name, config in properties.items() if config.get("type") == "title"),
        None,
    )
    if title_property_name is None:
        raise ValueError("No title property found in Notion database")

    return title_property_name


def _match_data_key(property_name, data):
    if property_name in data:
        return property_name

    for candidate in PROPERTY_ALIASES.get(property_name, ()):
        if candidate in data:
            return candidate

    lowered = str(property_name).lower()
    for key in data:
        if str(key).lower() == lowered:
            return key

    return None


def _parse_number(value):
    if value is None:
        return None

    if isinstance(value, (int, float)):
        return value

    cleaned = str(value).strip().replace(",", "").replace("%", "")
    if not cleaned:
        return None

    cleaned = re.sub(r"[^0-9.+-]", "", cleaned)
    if not cleaned or cleaned in {"+", "-"}:
        return None

    try:
        return int(cleaned)
    except ValueError:
        try:
            return float(cleaned)
        except ValueError:
            return None


def _parse_date(value):
    if value is None:
        return None

    text = str(value).strip()
    if not text:
        return None

    if len(text) == 7 and text.isdigit():
        year = int(text[:3]) + 1911
        month = int(text[3:5])
        day = int(text[5:7])
        return f"{year:04d}-{month:02d}-{day:02d}"

    match = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
    if match:
        return match.group(1)

    return None


def _pick_date_value(data):
    for key in DATE_PROPERTY_CANDIDATES:
        if key in data:
            parsed = _parse_date(data[key])
            if parsed:
                return parsed
    return None


def _build_property_value(property_type, value):
    if property_type == "number":
        parsed = _parse_number(value)
        if parsed is None:
            return None
        return {"number": parsed}

    if property_type == "date":
        parsed = _parse_date(value)
        if parsed is None:
            return None
        return {"date": {"start": parsed}}

    if property_type == "rich_text":
        text = _normalize_text(value).strip()
        if not text:
            return None
        return {"rich_text": [{"text": {"content": text[:2000]}}]}

    return None


def _build_properties(title, data, database_schema):
    properties = database_schema.get("properties", {})
    title_property_name = _get_title_property_name(database_schema)
    notion_properties = {
        title_property_name: {
            "title": [
                {"text": {"content": title.strip()[:200]}}
            ]
        }
    }
    used_keys = set()

    for property_name, property_config in properties.items():
        if property_name == title_property_name:
            continue

        # Mapping is intentionally schema-driven so renaming columns in Notion usually only requires
        # updating aliases here, rather than changing crawler payload shapes everywhere.
        property_type = property_config.get("type")
        matched_key = _match_data_key(property_name, data)
        value = data.get(matched_key) if matched_key is not None else None

        if matched_key is None and property_type == "date":
            value = _pick_date_value(data)
            if value is not None:
                matched_key = "__derived_date__"

        property_value = _build_property_value(property_type, value)
        if property_value is None:
            continue

        notion_properties[property_name] = property_value
        if matched_key and matched_key != "__derived_date__":
            used_keys.add(matched_key)

    return notion_properties, used_keys


def _build_content(data, used_keys):
    if not isinstance(data, dict):
        raise TypeError("data must be a dict")

    remaining = [(key, value) for key, value in data.items() if key not in used_keys]
    if not remaining:
        return ""

    content = "\n".join(f"{key}: {value}" for key, value in remaining)
    return _normalize_text(content)[:NOTION_TEXT_LIMIT]


def send_notion(title, data):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("title must be a non-empty string")

    api_key = _load_notion_config()
    database_id = _load_database_id(data)
    headers = _build_headers(api_key)
    database_schema = _fetch_database_schema(database_id, headers)
    properties, used_keys = _build_properties(title, data, database_schema)
    content = _build_content(data, used_keys)

    payload = {
        "parent": {"database_id": database_id},
        "properties": properties,
    }

    if content:
        payload["children"] = [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {
                    "rich_text": [
                        {
                            "type": "text",
                            "text": {"content": content}
                        }
                    ]
                }
            }
        ]

    response = requests.post(
        NOTION_API_URL,
        json=payload,
        headers=headers,
        timeout=NOTION_API_TIMEOUT,
    )
    response.raise_for_status()
