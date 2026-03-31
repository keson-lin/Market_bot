from datetime import datetime
from zoneinfo import ZoneInfo


def get_market_event():
    """與 GitHub Actions 排程對齊；時間窗略寬以吸收 runner 排隊延遲。"""
    tw = datetime.now(ZoneInfo("Asia/Taipei"))
    us = datetime.now(ZoneInfo("America/New_York"))

    if tw.hour == 9 and tw.minute < 15:
        return "TW_OPEN"

    if tw.hour == 13 and 25 <= tw.minute < 45:
        return "TW_CLOSE"

    if us.hour == 9 and 25 <= us.minute < 45:
        return "US_OPEN"

    if us.hour == 16 and us.minute < 15:
        return "US_CLOSE"

    return None
