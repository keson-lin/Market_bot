from utils.time_utils import get_market_event
from Crawler.TW_Market_Bot import tw_open_crawler, tw_close_crawler
from Crawler.US_Market_Bot import us_open_crawler, us_close_crawler
from notifier.discord import send_discord
from notifier.notion import send_notion


def _is_mock_data(data):
    # Scheduled jobs should skip mock payloads so test data does not leak into production channels.
    return isinstance(data, dict) and data.get("mode") == "mock"


def _is_error_data(data):
    # Crawlers return a structured error payload instead of raising immediately so callers can decide
    # whether to retry, alert, or skip. The main workflow treats these as hard failures.
    return isinstance(data, dict) and bool(data.get("error"))


def _validate_market_data(data, required_fields):
    # Validate before notifying so partial/failed crawler results do not end up in Discord/Notion.
    if not isinstance(data, dict):
        raise TypeError("crawler result must be a dict")

    if _is_error_data(data):
        raise RuntimeError(str(data.get("error")))

    missing_fields = [field for field in required_fields if str(data.get(field, "")).strip() == ""]
    if missing_fields:
        raise RuntimeError(f"missing required fields: {', '.join(missing_fields)}")


def notify_all(title, data):
    # Send to both channels independently and report a combined error if either one fails.
    errors = []

    try:
        send_discord(title, data)
    except Exception as error:
        errors.append(f"discord: {error}")

    try:
        send_notion(title, data)
    except Exception as error:
        errors.append(f"notion: {error}")

    if errors:
        raise RuntimeError("; ".join(errors))


def main():
    event = get_market_event()

    # Each event defines the minimum fields we consider "safe to publish".
    # If a provider changes format and a critical value goes missing, the job should fail loudly.
    if event == "TW_OPEN":
        data = tw_open_crawler()
        if _is_mock_data(data):
            print("Skip notify: TW_OPEN — no TW_OPEN_API_URL configured (mock)")
            return
        _validate_market_data(data, ["日期", "台指夜盤", "市場未平倉期貨", "TSMC ADR", "TWD/USD匯率"])
        notify_all("台股開盤資料", data)

    elif event == "TW_CLOSE":
        data = tw_close_crawler()
        if _is_mock_data(data):
            print("Skip notify: TW_CLOSE — no TW_CLOSE_API_URL configured (mock)")
            return
        _validate_market_data(data, ["日期", "外資", "投信", "自營商", "融資率", "融券率"])
        notify_all("台股收盤資料", data)

    elif event == "US_OPEN":
        data = us_open_crawler()
        if _is_mock_data(data):
            print("Skip notify: US_OPEN — no US_OPEN_API_URL configured (mock)")
            return
        _validate_market_data(data, ["日期", "TSMC ADR", "DXY", 'SP500"F"', 'US100"F"', 'US30"F"', "VIX"])
        notify_all("美股開盤資料", data)

    elif event == "US_CLOSE":
        data = us_close_crawler()
        if _is_mock_data(data):
            print("Skip notify: US_CLOSE — no US_CLOSE_API_URL configured (mock)")
            return
        _validate_market_data(data, ["日期", "AMD", "APPLE", "AMAZN", "META", "MICROSOFT", "NVDIA", "TESLA", "SP500", "US100", "US30", "VIX"])
        notify_all("美股收盤資料", data)

    else:
        print("No market event")


if __name__ == "__main__":
    main()
