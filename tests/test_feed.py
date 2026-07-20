import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

from job_rss.config import AppConfig
from job_rss.feed import render_rss
from job_rss.models import Job


class FeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = AppConfig.load(Path(__file__).parents[1] / "config.json")

    def test_feed_is_valid_rss_with_expected_job_fields(self) -> None:
        job = Job(
            reference="10001-test-S",
            title="Sachbearbeiter/in Bürgerbüro",
            employer="Stadt Geislingen an der Steige",
            city="Geislingen an der Steige",
            postcode="73312",
            region="Baden Württemberg",
            distance_km=1,
            published_date="2026-07-15",
            updated_at="2026-07-15T12:00:00",
            external_url="",
            besoldungsgruppen=("A9",),
            application_deadline="2026-08-09",
            source_name="Direkt: Stadt Geislingen an der Steige",
            source_url="https://www.geislingen.de/stellenangebote",
        )

        content = render_rss(
            [job], self.config, "http://127.0.0.1:8787/jobs.xml"
        )
        root = ET.fromstring(content)
        item = root.find("./channel/item")

        self.assertEqual(root.tag, "rss")
        self.assertIsNotNone(item)
        self.assertIn("Geislingen", item.findtext("title", ""))
        self.assertEqual(item.findtext("guid"), "ba:10001-test-S")
        self.assertIn("73312", item.findtext("description", ""))
        self.assertIn("A9", item.findtext("description", ""))
        self.assertIn("09.08.2026", item.findtext("description", ""))
        self.assertIn("Direkt: Stadt Geislingen", item.findtext("description", ""))


if __name__ == "__main__":
    unittest.main()
