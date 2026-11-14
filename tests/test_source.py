import json
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from job_rss.config import AppConfig
from job_rss.models import Job
from job_rss.source import (
    BundesagenturSource,
    ServiceBundSource,
    SourceError,
    build_search_url,
    extract_application_deadline,
    extract_besoldungsgruppen,
    extract_html_job_table,
    extract_service_bund_detail,
    extract_search_result,
)


class SourceTests(unittest.TestCase):
    def test_service_bund_partial_failures_keep_successful_jobs(self) -> None:
        config = replace(AppConfig.load(Path(__file__).parents[1] / "config.json"),
                         service_bund_queries=("good", "bad"))
        source = ServiceBundSource(config)
        good = Job(reference="1", title="Sachbearbeitung", employer="Stadt Ulm",
                   city="Ulm", postcode="89073", region="", distance_km=31,
                   published_date="", updated_at="", external_url="",
                   besoldungsgruppen=("A8",))

        def get_rss(query: str) -> list[dict[str, str]]:
            if query == "bad":
                raise SourceError("Suche offline")
            return [{"title": "Sachbearbeitung", "link": "https://example.org/1"},
                    {"title": "Sachbearbeiter", "link": "https://example.org/2"}]

        def get_detail(item: dict[str, str]) -> Job:
            if item["link"].endswith("2"):
                raise SourceError("Detail offline")
            return good

        with patch.object(source, "_fetch_rss", side_effect=get_rss), \
             patch.object(source, "_fetch_detail", side_effect=get_detail):
            result = source.fetch_jobs()

        self.assertEqual([job.reference for job in result], ["1"])
        self.assertEqual(len(source.errors), 2)
        self.assertTrue(any("Suche 'bad'" in error for error in source.errors))
        self.assertTrue(any("https://example.org/2" in error for error in source.errors))

    def test_service_bund_all_searches_failing_is_not_successful_empty_result(self) -> None:
        config = replace(AppConfig.load(Path(__file__).parents[1] / "config.json"),
                         service_bund_queries=("one", "two"))
        source = ServiceBundSource(config)
        with patch.object(source, "_fetch_rss", side_effect=SourceError("offline")):
            with self.assertRaisesRegex(SourceError, "Keine service.bund.de-Suchanfrage"):
                source.fetch_jobs()

    def test_service_bund_all_details_failing_is_not_successful_empty_result(self) -> None:
        config = replace(AppConfig.load(Path(__file__).parents[1] / "config.json"),
                         service_bund_queries=("one",))
        source = ServiceBundSource(config)
        items = [{"title": "Sachbearbeitung", "link": "https://example.org/1"}]
        with patch.object(source, "_fetch_rss", return_value=items), \
             patch.object(source, "_fetch_detail", side_effect=SourceError("offline")):
            with self.assertRaisesRegex(SourceError, "Keine service.bund.de-Stellendetails"):
                source.fetch_jobs()

    def test_ba_detail_error_keeps_other_jobs_and_reports_failure(self) -> None:
        config = AppConfig.load(Path(__file__).parents[1] / "config.json")
        source = BundesagenturSource(config)
        jobs = [
            Job(reference=reference, title="Sachbearbeitung", employer="Stadt Ulm",
                city="Ulm", postcode="89073", region="", distance_km=31,
                published_date="", updated_at="", external_url="")
            for reference in ("ok", "broken")
        ]

        def get_detail(job: Job) -> Job:
            if job.reference == "broken":
                raise SourceError("BA-Stellendetail konnte nicht geladen werden: broken")
            return replace(job, besoldungsgruppen=("A9",))

        with patch.object(source, "_fetch_job_detail", side_effect=get_detail):
            result = source.fetch_job_details(jobs)

        self.assertEqual([job.reference for job in result], ["ok"])
        self.assertEqual(result[0].besoldungsgruppen, ("A9",))
        self.assertEqual(source.errors, ["BA-Stellendetail konnte nicht geladen werden: broken"])

    def test_ba_failed_search_does_not_discard_successful_search(self) -> None:
        config = replace(AppConfig.load(Path(__file__).parents[1] / "config.json"),
                         search_queries=("good", "bad"))
        source = BundesagenturSource(config)

        def get_page(query: str, page: int) -> dict:
            if query == "bad":
                raise SourceError("BA-Suche bad nicht erreichbar")
            return {"ergebnisliste": [{"referenznummer": "ok", "stellenangebotsTitel": "Sachbearbeitung", "firma": "Stadt Ulm"}], "maxErgebnisse": 1, "size": 25}

        with patch.object(source, "_fetch_page", side_effect=get_page):
            result = source.fetch_jobs()

        self.assertEqual([job.reference for job in result], ["ok"])
        self.assertEqual(source.errors, ["BA-Suche bad nicht erreichbar"])

    def test_ba_all_details_failing_is_not_successful_empty_result(self) -> None:
        config = AppConfig.load(Path(__file__).parents[1] / "config.json")
        source = BundesagenturSource(config)
        job = Job(reference="broken", title="Sachbearbeitung", employer="Stadt Ulm",
                  city="Ulm", postcode="89073", region="", distance_km=31,
                  published_date="", updated_at="", external_url="")
        with patch.object(source, "_fetch_job_detail", side_effect=SourceError("offline")):
            with self.assertRaisesRegex(SourceError, "Keine BA-Stellendetails"):
                source.fetch_job_details([job])

    def test_ba_all_searches_failing_is_not_a_successful_empty_result(self) -> None:
        config = replace(AppConfig.load(Path(__file__).parents[1] / "config.json"),
                         search_queries=("one", "two"))
        source = BundesagenturSource(config)
        with patch.object(source, "_fetch_page", side_effect=SourceError("offline")):
            with self.assertRaisesRegex(SourceError, "Keine BA-Suchanfrage"):
                source.fetch_jobs()

    def test_extracts_embedded_ba_search_result(self) -> None:
        state = {"suchergebnis": {"ergebnisliste": [{"referenznummer": "abc"}]}}
        page = (
            '<html><script id="ng-state" type="application/json">'
            + json.dumps(state)
            + "</script></html>"
        )

        result = extract_search_result(page)

        self.assertEqual(result["ergebnisliste"][0]["referenznummer"], "abc")

    def test_missing_state_raises_clear_error(self) -> None:
        with self.assertRaises(SourceError):
            extract_search_result("<html></html>")

    def test_search_url_contains_location_and_radius(self) -> None:
        url = build_search_url("Sachbearbeiter Stadt", "Geislingen an der Steige", 50.0)
        self.assertIn("Geislingen+an+der+Steige", url)
        self.assertIn("umkreis=50", url)

    def test_extracts_explicit_a8_and_a9_groups(self) -> None:
        description = (
            "Unser Angebot: Besoldungsgruppen A 8 bis A9 LBesGBW "
            "oder Entgeltgruppe 8 TVöD."
        )

        self.assertEqual(extract_besoldungsgruppen(description), ("A8", "A9"))

    def test_does_not_infer_a8_or_a9_from_up_to_a12(self) -> None:
        description = "Vergütung nach TVöD beziehungsweise bis Besoldungsgruppe A12."

        self.assertEqual(extract_besoldungsgruppen(description), ("A12",))

    def test_ignores_autobahn_a8_without_besoldungs_context(self) -> None:
        description = "Der Arbeitsort liegt verkehrsgünstig an der Autobahn A8."

        self.assertEqual(extract_besoldungsgruppen(description), ())

    def test_extracts_numeric_and_written_application_deadlines(self) -> None:
        numeric = "Wir freuen uns auf Ihre Bewerbung bis spätestens 23.08.2026."
        written = "Bitte bewerben Sie sich bis spätestens 26. Juli 2026."

        self.assertEqual(extract_application_deadline(numeric), "2026-08-23")
        self.assertEqual(extract_application_deadline(written), "2026-07-26")

    def test_extracts_service_bund_structured_fields(self) -> None:
        page = """
        <!--Arbeitgeber einfügen--><p>Arbeitgeber: Stadt Beispiel </p>
        <dl><dt>Ort</dt><dd>Beispielstadt<br><a>Karte anschauen</a></dd>
        <dt>Bewerbungsfrist</dt><dd>09.08.2026</dd>
        <dt>Laufbahn / Entgeltgruppe</dt><dd>Mittlerer Dienst | A 9</dd></dl>
        """

        details = extract_service_bund_detail(page)

        self.assertEqual(details["employer"], "Stadt Beispiel")
        self.assertEqual(details["city"], "Beispielstadt")
        self.assertEqual(details["deadline"], "2026-08-09")
        self.assertIn("A 9", details["compensation"])

    def test_extracts_rows_from_municipal_job_table(self) -> None:
        page = """
        <table id="publicationsList"><tbody><tr>
        <td class="index-job-portal-title-link"><a href="/123/de/job.html">Sachbearbeiter*in</a></td>
        <td class="index-job-portal-custom-select-multi-3">Besoldungsgruppe A9</td>
        <td class="index-job-portal-application-deadline">31.07.2026</td>
        </tr></tbody></table>
        """

        rows = extract_html_job_table(page)

        self.assertEqual(rows[0]["link"], "/123/de/job.html")
        self.assertEqual(rows[0]["deadline"], "31.07.2026")


if __name__ == "__main__":
    unittest.main()
