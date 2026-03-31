import os
from importlib import import_module

import requests

DISCORD_API_TIMEOUT = 10
DISCORD_MESSAGE_LIMIT = 1900
_TRUNCATION_NOTE = "\n...(truncated)"


def _select_webhook(data):
    config = import_module("config")
    market = ""
    if isinstance(data, dict):
        market = str(data.get("market", "")).upper()

    # Route US/TW messages independently when dedicated webhooks are configured.
    if market.startswith("US"):
        webhook = getattr(config, "DISCORD_WEBHOOK_US", None) or os.getenv("DISCORD_WEBHOOK_US")
        if webhook:
            return webhook

    if market.startswith("TW"):
        webhook = getattr(config, "DISCORD_WEBHOOK_TW", None) or os.getenv("DISCORD_WEBHOOK_TW")
        if webhook:
            return webhook

    return getattr(config, "DISCORD_WEBHOOK", None) or os.getenv("DISCORD_WEBHOOK")


def _load_discord_webhook(data):
    webhook = _select_webhook(data)

    if not webhook:
        raise ValueError("Discord webhook is not configured")

    if not webhook.startswith("https://"):
        raise ValueError("Discord webhook must be a valid HTTPS URL")

    return webhook


def _build_message(title, data):
    if not isinstance(title, str) or not title.strip():
        raise ValueError("title must be a non-empty string")

    if not isinstance(data, dict):
        raise TypeError("data must be a dict")

    lines = [f"**{title.strip()}**"]
    for key, value in data.items():
        lines.append(f"{key}: {value}")

    message = "\n".join(lines)
    if len(message) <= DISCORD_MESSAGE_LIMIT:
        return message
    # Preserve the start of the payload because the headline and first few fields are usually the most useful.
    max_body = DISCORD_MESSAGE_LIMIT - len(_TRUNCATION_NOTE)
    return message[:max_body] + _TRUNCATION_NOTE


def send_discord(title, data):
    webhook = _load_discord_webhook(data)
    message = _build_message(title, data)

    response = requests.post(
        webhook,
        json={"content": message},
        timeout=DISCORD_API_TIMEOUT,
    )
    response.raise_for_status()
