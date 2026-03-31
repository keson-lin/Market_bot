import unittest
from unittest.mock import patch

import config
from Crawler.TW_Market_Bot import _compute_margin_usage_from_detail_rows
from Crawler.US_Market_Bot import _extract_latest_pc_ratio, _fetch_stooq_quote
from main import _is_error_data, _validate_market_data
from notifier.discord import _select_webhook
from notifier.notion import _pick_date_value, _select_database_id


class MarketBotSmokeTests(unittest.TestCase):
    def test_validate_market_data_rejects_error_payload(self):
        with self.assertRaises(RuntimeError):
            _validate_market_data({"market": "TW_OPEN", "error": "boom"}, ["日期"])

    def test_is_error_data_detects_crawler_error(self):
        self.assertTrue(_is_error_data({"market": "US_CLOSE", "error": "timeout"}))
        self.assertFalse(_is_error_data({"market": "US_CLOSE", "AMD": "201.99"}))

    def test_compute_margin_usage_from_detail_rows_uses_same_day_rows(self):
        rows = [
            ["2330", "台積電", "0", "0", "0", "100", "120", "1000", "0", "0", "0", "10", "20", "200", "0", ""],
            ["2317", "鴻海", "0", "0", "0", "80", "90", "500", "0", "0", "0", "5", "10", "100", "0", ""],
        ]
        financing_ratio, short_ratio = _compute_margin_usage_from_detail_rows(rows)
        self.assertEqual(financing_ratio, "14")
        self.assertEqual(short_ratio, "10")

    def test_extract_latest_pc_ratio_reads_last_row(self):
        html = """
        <h3>Total</h3>
        <table><tbody>
            <tr><td>09:00 AM</td><td>100</td><td>50</td><td>150</td><td>0.50</td></tr>
            <tr><td>09:30 AM</td><td>200</td><td>140</td><td>340</td><td>0.70</td></tr>
        </tbody></table>
        """
        self.assertEqual(_extract_latest_pc_ratio("Total", html), "0.70")

    def test_select_webhook_prefers_market_specific_webhook(self):
        with patch.object(config, "DISCORD_WEBHOOK", "https://discord.com/api/webhooks/default"), patch.object(
            config,
            "DISCORD_WEBHOOK_US",
            "https://discord.com/api/webhooks/us",
        ), patch.object(config, "DISCORD_WEBHOOK_TW", "https://discord.com/api/webhooks/tw"):
            self.assertEqual(_select_webhook({"market": "US_CLOSE"}), "https://discord.com/api/webhooks/us")
            self.assertEqual(_select_webhook({"market": "TW_OPEN"}), "https://discord.com/api/webhooks/tw")

    def test_select_database_id_prefers_event_specific_database(self):
        with patch.dict(
            "os.environ",
            {
                "NOTION_DATABASE_ID": "",
                "NOTION_DATABASE_ID_US": "",
                "NOTION_DATABASE_ID_US_OPEN": "",
                "NOTION_DATABASE_ID_US_CLOSE": "",
                "NOTION_DATABASE_ID_TW": "",
                "NOTION_DATABASE_ID_TW_OPEN": "",
                "NOTION_DATABASE_ID_TW_CLOSE": "",
            },
            clear=False,
        ), patch.object(config, "NOTION_DATABASE_ID", "db-default"), patch.object(
            config,
            "NOTION_DATABASE_ID_US",
            "db-us",
        ), patch.object(config, "NOTION_DATABASE_ID_US_OPEN", "db-us-open"), patch.object(
            config,
            "NOTION_DATABASE_ID_US_CLOSE",
            None,
        ), patch.object(config, "NOTION_DATABASE_ID_TW", "db-tw"), patch.object(
            config,
            "NOTION_DATABASE_ID_TW_CLOSE",
            "db-tw-close",
        ), patch.object(config, "NOTION_DATABASE_ID_TW_OPEN", None):
            self.assertEqual(_select_database_id({"market": "US_OPEN"}), "db-us-open")
            self.assertEqual(_select_database_id({"market": "TW_CLOSE"}), "db-tw-close")
            self.assertEqual(_select_database_id({"market": "US_CLOSE"}), "db-us")

    def test_pick_date_value_accepts_iso_and_roc_dates(self):
        self.assertEqual(_pick_date_value({"日期": "2026-03-31 09:00:00"}), "2026-03-31")
        self.assertEqual(_pick_date_value({"Date": "1150331"}), "2026-03-31")

    def test_fetch_stooq_quote_parses_daily_csv(self):
        content = "SPY.US,20260327,210023,642.5,642.66,633.105,634.09,103649368,\n"
        with patch("Crawler.US_Market_Bot._fetch_text", return_value=content):
            quote = _fetch_stooq_quote("spy.us")

        self.assertEqual(quote["symbol"], "SPY.US")
        self.assertEqual(quote["date"], "2026-03-27")
        self.assertEqual(quote["close"], "634.09")


if __name__ == "__main__":
    unittest.main()
