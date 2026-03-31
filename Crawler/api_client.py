import json

import requests

from config import MARKET_API_AUTH_HEADER, MARKET_API_KEY, MARKET_API_TIMEOUT


def _stringify_value(value):
    # Notifiers expect plain strings, so nested API objects are flattened before leaving the crawler layer.
    if isinstance(value, (str, int, float, bool)) or value is None:
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _normalize_payload(payload):
    if isinstance(payload, dict):
        return {str(key): _stringify_value(value) for key, value in payload.items()}

    if isinstance(payload, list):
        return {"items": _stringify_value(payload)}

    return {"value": _stringify_value(payload)}


def fetch_market_api_json(api_url, *, headers=None, params=None):
    if not api_url:
        raise ValueError("API URL is not configured")

    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)

    if MARKET_API_KEY:
        # Different data providers use different auth header names, so keep it configurable.
        request_headers[MARKET_API_AUTH_HEADER] = MARKET_API_KEY

    response = requests.get(
        api_url,
        headers=request_headers,
        params=params,
        timeout=MARKET_API_TIMEOUT,
    )
    response.raise_for_status()

    return response.json()


def fetch_market_api(api_url, *, headers=None, params=None):
    payload = fetch_market_api_json(
        api_url,
        headers=headers,
        params=params,
    )

    return _normalize_payload(payload)
