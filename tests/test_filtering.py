import json
import tempfile
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path

from job_rss.config import AppConfig
from job_rss.filtering import filter_jobs
from job_rss.models import Job


def make_job(
    reference: str,
    title: str,
    employer: str,
    distance: float,
    city: str = "Göppingen",
    besoldungsgruppen: tuple[str, ...] = ("A8",),
) -> Job:
    return Job(
        reference=reference,
        title=title,
        employer=employer,
        city=city,
        postcode="73033",
        region="Baden Württemberg",
        distance_km=distance,
        published_date="2026-07-15",
        updated_at="2026-07-15T12:00:00",
        external_url="",
        besoldungsgruppen=besoldungsgruppen,
    )


class FilteringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = AppConfig.load(Path(__file__).parents[1] / "config.json")

    def test_only_matching_municipal_jobs_within_radius_are_kept(self) -> None:
        jobs = [
            make_job("1", "Sachbearbeiter/in Bürgerbüro", "Stadt Göppingen", 18),
            make_job("2", "Sachbearbeiter Einkauf", "Private GmbH", 12),
            make_job("3", "Hausmeister/in", "Gemeinde Riederich", 42),
            make_job("4", "Sachbearbeiter/in", "Landratsamt Ostalbkreis", 51),
            make_job("5", "Sachbearbeitung Bauamt", "Gemeinde Riederich", 42),
            make_job("6", "Sachbearbeiter/in", "Stadtwerke Musterstadt", 10),
            make_job(
                "7",
                "Sachbearbeiter/in Kämmerei",
                "Stadt Göppingen",
                18,
                besoldungsgruppen=("A10",),
            ),
        ]

        result = filter_jobs(jobs, self.config)

        self.assertEqual([job.reference for job in result], ["1", "5"])

    def test_similar_cross_postings_are_deduplicated(self) -> None:
        jobs = [
            make_job(
                "new", "Sachbearbeiter (m/w/d) Organisation", "Stadt Geislingen", 1
            ),
            make_job(
                "old",
                "Sachbearbeiter/in Organisation",
                "Stadtverwaltung Geislingen",
                1,
            ),
        ]

        result = filter_jobs(jobs, self.config)

        self.assertEqual(len(result), 1)

    def test_expired_deadline_is_removed_but_today_is_still_valid(self) -> None:
        expired = replace(make_job("old", "Sachbearbeiter/in", "Stadt Ulm", 31), application_deadline="2026-07-19")
        valid = replace(make_job("today", "Sachbearbeiter/in", "Stadt Ulm", 31), application_deadline="2026-07-20")

        result = filter_jobs(
            [expired, valid], self.config, today=date(2026, 7, 20)
        )

        self.assertEqual([job.reference for job in result], ["today"])

    def test_expanded_administrative_titles_are_included(self) -> None:
        jobs = [
            make_job("vfa", "Verwaltungsfachangestellte/r Bürgerbüro", "Stadt Ulm", 31),
            make_job("leistung", "Leistungssachbearbeitung SGB II", "Landratsamt Göppingen", 17),
            make_job("verwaltung", "Mitarbeiter/in in der Verwaltung", "Gemeinde Beispiel", 20),
        ]

        result = filter_jobs(jobs, self.config)

        self.assertEqual({job.reference for job in result}, {"vfa", "leistung", "verwaltung"})

    def test_invalid_radius_is_rejected(self) -> None:
        raw = json.loads((Path(__file__).parents[1] / "config.json").read_text("utf-8"))
        raw["radius_km"] = 0
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                AppConfig.load(path)


if __name__ == "__main__":
    unittest.main()
