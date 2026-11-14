import unittest
from pathlib import Path
from unittest.mock import Mock

from job_rss.config import AppConfig
from job_rss.service import FeedService


class ServiceStatusTests(unittest.TestCase):
    def test_partial_source_failure_is_visible_in_status(self) -> None:
        config = AppConfig.load(Path(__file__).parents[1] / "config.json")
        service = FeedService(config)
        service.ba_source = Mock()
        service.ba_source.fetch_jobs.return_value = []
        service.ba_source.fetch_job_details.return_value = []
        service.ba_source.errors = ["Detail nicht erreichbar"]
        failing = Mock()
        failing.fetch_jobs.side_effect = RuntimeError("Portal nicht erreichbar")
        failing.errors = []
        service.additional_sources = [("Testportal", failing)]

        result = service.render("https://example.org/jobs.xml", force=True)

        self.assertEqual(result.job_count, 0)
        self.assertFalse(service.status["ok"])
        self.assertEqual(len(service.status["source_errors"]), 2)
        self.assertIsNotNone(service.status["refreshed_at"])


if __name__ == "__main__":
    unittest.main()
