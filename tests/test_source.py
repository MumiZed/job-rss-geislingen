import json
import unittest

from job_rss.source import (
    SourceError,
    build_search_url,
    extract_application_deadline,
    extract_besoldungsgruppen,
    extract_html_job_table,
    extract_service_bund_detail,
    extract_search_result,
)


class SourceTests(unittest.TestCase):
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
