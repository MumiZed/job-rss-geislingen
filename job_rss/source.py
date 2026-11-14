from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .config import (
    AppConfig,
    BiteSourceConfig,
    HtmlTableSourceConfig,
    MeinCheckInSourceConfig,
)
from .models import Job
from .ulm_tls import context_for_url


BA_SEARCH_URL = "https://www.arbeitsagentur.de/jobsuche/suche"
SERVICE_BUND_SEARCH_URL = (
    "https://www.service.bund.de/Content/DE/Stellen/Suche/Formular.html"
)
BITE_SEARCH_URL = "https://jobs.b-ite.com/api/v1/postings/search"


class SourceError(RuntimeError):
    """Die offizielle Stellenquelle konnte nicht verarbeitet werden."""


class _NgStateParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self._inside_target = False
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "script" and attributes.get("id") == "ng-state":
            self._inside_target = True

    def handle_data(self, data: str) -> None:
        if self._inside_target:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._inside_target:
            self._inside_target = False

    @property
    def state_text(self) -> str:
        return "".join(self.parts).strip()


def extract_search_result(page_html: str) -> dict[str, Any]:
    state = _extract_ng_state(page_html)
    result = state.get("suchergebnis")
    if not isinstance(result, dict):
        raise SourceError("BA-Suchergebnis fehlt in den strukturierten Daten")
    return result


def extract_job_detail(page_html: str) -> dict[str, Any]:
    state = _extract_ng_state(page_html)
    detail = state.get("jobdetail")
    if not isinstance(detail, dict):
        raise SourceError("BA-Stellendetail fehlt in den strukturierten Daten")
    return detail


def _extract_ng_state(page_html: str) -> dict[str, Any]:
    parser = _NgStateParser()
    parser.feed(page_html)
    if not parser.state_text:
        raise SourceError("Strukturierte BA-Suchdaten (ng-state) fehlen")
    try:
        state = json.loads(parser.state_text)
    except json.JSONDecodeError as error:
        raise SourceError("Strukturierte BA-Suchdaten sind ungültig") from error
    if not isinstance(state, dict):
        raise SourceError("Strukturierte BA-Daten haben ein ungültiges Format")
    return state


def extract_besoldungsgruppen(description: str) -> tuple[str, ...]:
    plain_text = unescape(description)
    plain_text = re.sub(r"<[^>]+>", " ", plain_text)
    plain_text = re.sub(r"https?://\S+", " ", plain_text)
    plain_text = re.sub(r"\s+", " ", plain_text)
    groups: set[int] = set()

    for anchor in re.finditer(
        r"(?i)\bbesold(?:ung|ungsgruppe(?:n)?)\b", plain_text
    ):
        context = plain_text[anchor.start() : anchor.start() + 220]
        groups.update(_a_grades_in_context(context))

    for match in re.finditer(
        r"\bA\s*(\d{1,2})\s*(?:L?BesG(?:BW|G)?|BBesG|BayBesG)\b",
        plain_text,
    ):
        groups.add(int(match.group(1)))

    return tuple(f"A{grade}" for grade in sorted(groups) if 1 <= grade <= 16)


def extract_application_deadline(description: str) -> str:
    plain_text = _plain_text(description)
    candidates: list[str] = []
    patterns = (
        r"(?i)\b(?:bewerbungsfrist|bewerbungsschluss)\b.{0,100}?"
        r"(\d{1,2}\.\s*\d{1,2}\.\s*\d{4}|\d{1,2}\.\s*[A-Za-zÄÖÜäöüß]+\s+\d{4})",
        r"(?i)\bbewerb\w*.{0,120}?\bbis(?:\s+zum|\s+spätestens)?\s+"
        r"(\d{1,2}\.\s*\d{1,2}\.\s*\d{4}|\d{1,2}\.\s*[A-Za-zÄÖÜäöüß]+\s+\d{4})",
    )
    for pattern in patterns:
        candidates.extend(match.group(1) for match in re.finditer(pattern, plain_text))
    for candidate in candidates:
        parsed = _parse_german_date(candidate)
        if parsed:
            return parsed.isoformat()
    return ""


def _a_grades_in_context(context: str) -> set[int]:
    groups = {
        int(match.group(1))
        for match in re.finditer(r"\bA\s*(\d{1,2})\b", context)
    }
    for match in re.finditer(
        r"\bA\s*(\d{1,2})\s*(?:bis|[-/])\s*(?:A\s*)?(\d{1,2})\b",
        context,
        re.IGNORECASE,
    ):
        groups.add(int(match.group(1)))
        groups.add(int(match.group(2)))
    return groups


def build_search_url(query: str, location: str, radius_km: float, page: int = 1) -> str:
    parameters = urlencode(
        {
            "angebotsart": 1,
            "was": query,
            "wo": location,
            "umkreis": _format_radius(radius_km),
            "page": page,
        }
    )
    return f"{BA_SEARCH_URL}?{parameters}"


def build_service_bund_rss_url(query: str, config: AppConfig) -> str:
    parameters = urlencode(
        {
            "searchResult": "true",
            "type": 0,
            "resultsPerPage": 100,
            "ambit_distance": _format_radius(config.radius_km),
            "jobsrss": "true",
            "city_zipcode": config.service_bund_location,
            "solr_opengeo_id": config.service_bund_opengeo_id,
            "nn": 4642046,
            "sortOrder": "dateOfIssue_dt desc",
            "templateQueryString": query,
        }
    )
    return f"{SERVICE_BUND_SEARCH_URL}?{parameters}"


class BundesagenturSource:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.errors: list[str] = []

    def fetch_jobs(self) -> list[Job]:
        self.errors = []
        first_pages: dict[str, dict[str, Any]] = {}
        with ThreadPoolExecutor(
            max_workers=min(
                self.config.max_parallel_requests, len(self.config.search_queries)
            )
        ) as executor:
            futures = {
                executor.submit(self._fetch_page, query, 1): query
                for query in self.config.search_queries
            }
            for future in as_completed(futures):
                query = futures[future]
                try:
                    first_pages[query] = future.result()
                except SourceError as error:
                    self.errors.append(str(error))

        if not first_pages:
            raise SourceError("Keine BA-Suchanfrage konnte geladen werden")

        page_tasks: list[tuple[str, int]] = []
        for query, result in first_pages.items():
            result_count = int(result.get("maxErgebnisse") or 0)
            page_size = max(1, int(result.get("size") or 25))
            page_count = min(
                self.config.max_pages_per_query,
                max(1, math.ceil(result_count / page_size)),
            )
            page_tasks.extend((query, page) for page in range(2, page_count + 1))

        additional_pages: list[dict[str, Any]] = []
        if page_tasks:
            with ThreadPoolExecutor(
                max_workers=min(self.config.max_parallel_requests, len(page_tasks))
            ) as executor:
                futures = {
                    executor.submit(self._fetch_page, query, page): (query, page)
                    for query, page in page_tasks
                }
                for future in as_completed(futures):
                    try:
                        additional_pages.append(future.result())
                    except SourceError as error:
                        self.errors.append(str(error))

        raw_jobs: list[dict[str, Any]] = []
        for result in [*first_pages.values(), *additional_pages]:
            jobs = result.get("ergebnisliste", [])
            if isinstance(jobs, list):
                raw_jobs.extend(job for job in jobs if isinstance(job, dict))
        return _map_jobs(raw_jobs)

    def fetch_job_details(self, jobs: list[Job]) -> list[Job]:
        if not jobs:
            return []
        detailed_by_reference: dict[str, Job] = {}
        with ThreadPoolExecutor(
            max_workers=min(self.config.max_parallel_requests, len(jobs))
        ) as executor:
            futures = {
                executor.submit(self._fetch_job_detail, job): job.reference
                for job in jobs
            }
            for future in as_completed(futures):
                try:
                    detailed = future.result()
                except SourceError as error:
                    self.errors.append(str(error))
                    continue
                detailed_by_reference[detailed.reference] = detailed
        if not detailed_by_reference:
            raise SourceError("Keine BA-Stellendetails konnten geladen werden")
        return [
            detailed_by_reference[job.reference]
            for job in jobs
            if job.reference in detailed_by_reference
        ]

    def _fetch_page(self, query: str, page: int) -> dict[str, Any]:
        url = build_search_url(
            query, self.config.base_location, self.config.radius_km, page
        )
        request = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; Job-RSS-Geislingen/1.0)",
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Encoding": "identity",
                "Accept-Language": "de-DE,de;q=0.9",
            },
        )
        last_error: Exception | None = None
        for attempt in range(1, self.config.request_retries + 1):
            try:
                with urlopen(
                    request, timeout=self.config.request_timeout_seconds
                ) as response:
                    charset = response.headers.get_content_charset() or "utf-8"
                    page_html = response.read().decode(charset, errors="replace")
                return extract_search_result(page_html)
            except (HTTPError, URLError, TimeoutError, SourceError) as error:
                last_error = error
                if attempt < self.config.request_retries:
                    time.sleep(0.5 * attempt)
        raise SourceError(
            f"BA-Jobsuche konnte nicht geladen werden: {query!r}, Seite {page}"
        ) from last_error

    def _fetch_job_detail(self, job: Job) -> Job:
        request = Request(
            job.ba_url,
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; Job-RSS-Geislingen/1.0)",
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Encoding": "identity",
                "Accept-Language": "de-DE,de;q=0.9",
            },
        )
        last_error: Exception | None = None
        for attempt in range(1, self.config.request_retries + 1):
            try:
                with urlopen(
                    request, timeout=self.config.request_timeout_seconds
                ) as response:
                    charset = response.headers.get_content_charset() or "utf-8"
                    page_html = response.read().decode(charset, errors="replace")
                detail = extract_job_detail(page_html)
                description = str(
                    detail.get("stellenangebotsBeschreibung") or ""
                )
                return replace(
                    job,
                    besoldungsgruppen=extract_besoldungsgruppen(description),
                    application_deadline=extract_application_deadline(description),
                )
            except (HTTPError, URLError, TimeoutError, SourceError) as error:
                last_error = error
                if attempt < self.config.request_retries:
                    time.sleep(0.5 * attempt)
        raise SourceError(
            f"BA-Stellendetail konnte nicht geladen werden: {job.reference}"
        ) from last_error


def _map_jobs(raw_jobs: Iterable[dict[str, Any]]) -> list[Job]:
    jobs_by_reference: dict[str, Job] = {}
    for raw in raw_jobs:
        reference = str(raw.get("referenznummer") or "").strip()
        title = str(raw.get("stellenangebotsTitel") or "").strip()
        employer = str(raw.get("firma") or "").strip()
        if not reference or not title or not employer:
            continue

        locations = raw.get("stellenlokationen") or []
        location = locations[0] if isinstance(locations, list) and locations else {}
        address = location.get("adresse", {}) if isinstance(location, dict) else {}
        distance = _as_float(raw.get("entfernung"), default=9999.0)
        published = str(
            raw.get("datumErsteVeroeffentlichung")
            or (raw.get("veroeffentlichungszeitraum") or {}).get("von")
            or ""
        ).strip()
        job = Job(
            reference=reference,
            title=title,
            employer=employer,
            city=str(address.get("ort") or "").strip(),
            postcode=str(address.get("plz") or "").strip(),
            region=str(address.get("region") or "").replace("_", " ").title(),
            distance_km=distance,
            published_date=published,
            updated_at=str(raw.get("aenderungsdatum") or published).strip(),
            external_url=str(raw.get("externeURL") or "").strip(),
        )
        existing = jobs_by_reference.get(reference)
        if existing is None or job.updated_at > existing.updated_at:
            jobs_by_reference[reference] = job
    return list(jobs_by_reference.values())


def _as_float(value: Any, *, default: float) -> float:
    try:
        return float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return default


def _format_radius(radius_km: float) -> str:
    return str(int(radius_km)) if radius_km.is_integer() else str(radius_km)


class ServiceBundSource:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.errors: list[str] = []

    def fetch_jobs(self) -> list[Job]:
        self.errors = []
        items_by_url: dict[str, dict[str, str]] = {}
        successful_searches = 0
        with ThreadPoolExecutor(
            max_workers=min(
                self.config.max_parallel_requests,
                len(self.config.service_bund_queries),
            )
        ) as executor:
            futures = {
                executor.submit(self._fetch_rss, query): query
                for query in self.config.service_bund_queries
            }
            for future in as_completed(futures):
                try:
                    items = future.result()
                    successful_searches += 1
                except SourceError as error:
                    self.errors.append(f"Suche {futures[future]!r}: {error}")
                    continue
                for item in items:
                    url = _clean_url(item["link"])
                    if url and _title_matches(item["title"], self.config):
                        items_by_url[url] = {**item, "link": url}

        if not successful_searches:
            raise SourceError("Keine service.bund.de-Suchanfrage konnte geladen werden")
        if not items_by_url:
            return []
        jobs: list[Job] = []
        with ThreadPoolExecutor(
            max_workers=min(self.config.max_parallel_requests, len(items_by_url))
        ) as executor:
            futures = {
                executor.submit(self._fetch_detail, item): url
                for url, item in items_by_url.items()
            }
            for future in as_completed(futures):
                try:
                    jobs.append(future.result())
                except SourceError as error:
                    self.errors.append(f"Stellendetail {futures[future]}: {error}")
                    continue
        if not jobs:
            raise SourceError("Keine service.bund.de-Stellendetails konnten geladen werden")
        return jobs

    def _fetch_rss(self, query: str) -> list[dict[str, str]]:
        url = build_service_bund_rss_url(query, self.config)
        xml_text = _request_text(url, self.config)
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as error:
            raise SourceError("service.bund.de lieferte ungültiges RSS") from error
        items: list[dict[str, str]] = []
        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            if title and link:
                items.append(
                    {
                        "title": title,
                        "link": link,
                        "pubDate": (item.findtext("pubDate") or "").strip(),
                        "source_url": url,
                    }
                )
        return items

    def _fetch_detail(self, item: dict[str, str]) -> Job:
        page_html = _request_text(item["link"], self.config)
        details = extract_service_bund_detail(page_html)
        employer = details.get("employer", "")
        if not employer:
            raise SourceError("Arbeitgeber fehlt im service.bund.de-Stellendetail")
        compensation = details.get("compensation", "")
        groups = extract_besoldungsgruppen(
            page_html + f" Besoldungsgruppe {compensation}"
        )
        published, updated = _rss_dates(item.get("pubDate", ""))
        path = urlsplit(item["link"]).path
        reference = path.rsplit("/", 1)[-1].removesuffix(".html")
        is_interamt = "/interamt/" in path.lower()
        return Job(
            reference=reference,
            title=item["title"],
            employer=employer,
            city=details.get("city", ""),
            postcode=details.get("postcode", ""),
            region="",
            distance_km=None,
            published_date=published,
            updated_at=updated,
            external_url="",
            besoldungsgruppen=groups,
            application_deadline=details.get("deadline", ""),
            detail_url=item["link"],
            source_key="interamt" if is_interamt else "service-bund",
            source_name=(
                "Interamt via service.bund.de" if is_interamt else "service.bund.de"
            ),
            source_url=item["source_url"],
        )


def extract_service_bund_detail(page_html: str) -> dict[str, str]:
    details: dict[str, str] = {}
    employer_match = re.search(
        r"(?is)<!--Arbeitgeber[^>]*-->\s*<p[^>]*>\s*Arbeitgeber:\s*(.*?)</p>",
        page_html,
    )
    if employer_match:
        details["employer"] = _plain_text(employer_match.group(1))
    for match in re.finditer(
        r"(?is)<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", page_html
    ):
        label = _plain_text(match.group(1)).casefold()
        value = _plain_text(match.group(2)).replace("Karte anschauen", "").strip()
        if label == "ort":
            details["city"] = value
        elif label == "bewerbungsfrist":
            parsed = _parse_german_date(value)
            details["deadline"] = parsed.isoformat() if parsed else ""
        elif label == "laufbahn / entgeltgruppe":
            details["compensation"] = value
    return details


class BiteMunicipalSource:
    def __init__(self, config: AppConfig, source: BiteSourceConfig) -> None:
        self.config = config
        self.source = source

    def fetch_jobs(self) -> list[Job]:
        payload = {
            "key": self.source.api_key,
            "channel": self.source.channel,
            "locale": "de",
            "sort": {"by": "title", "order": "asc"},
            "origin": self.source.listing_url,
        }
        response_text = _request_text(
            BITE_SEARCH_URL,
            self.config,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json;charset=utf-8",
                "Bite-JobsApi-Client": "v5-20230925-9df79de",
            },
        )
        try:
            response = json.loads(response_text)
        except json.JSONDecodeError as error:
            raise SourceError(f"{self.source.name} lieferte ungültiges JSON") from error
        postings = response.get("jobPostings", [])
        candidates = [
            posting
            for posting in postings
            if isinstance(posting, dict)
            and _title_matches(str(posting.get("title") or ""), self.config)
        ]
        jobs: list[Job] = []
        for posting in candidates:
            detail_url = str(posting.get("url") or "").strip()
            if not detail_url:
                continue
            raw_html = _request_text(f"{detail_url}/raw", self.config)
            employer = posting.get("employer") or {}
            address = posting.get("address") or {}
            deadline = _iso_date(str(posting.get("endsOn") or ""))
            jobs.append(
                Job(
                    reference=str(posting.get("id") or ""),
                    title=str(posting.get("title") or "").strip(),
                    employer=str(employer.get("name") or "").strip(),
                    city=str(address.get("city") or "").strip(),
                    postcode=str(address.get("postCode") or "").strip(),
                    region="",
                    distance_km=self.source.distance_km,
                    published_date=_iso_date(str(posting.get("startsOn") or "")),
                    updated_at=str(posting.get("modifiedOn") or "").strip(),
                    external_url="",
                    besoldungsgruppen=extract_besoldungsgruppen(raw_html),
                    application_deadline=(
                        deadline or extract_application_deadline(raw_html)
                    ),
                    detail_url=detail_url,
                    source_key="direkt-bite",
                    source_name=self.source.name,
                    source_url=self.source.listing_url,
                )
            )
        return jobs


class HtmlTableMunicipalSource:
    def __init__(self, config: AppConfig, source: HtmlTableSourceConfig) -> None:
        self.config = config
        self.source = source

    def fetch_jobs(self) -> list[Job]:
        page_html = _request_text(self.source.listing_url, self.config)
        jobs: list[Job] = []
        for row in extract_html_job_table(page_html):
            title = row.get("title", "")
            if not _title_matches(title, self.config):
                continue
            detail_url = urljoin(self.source.listing_url, row.get("link", ""))
            reference = urlsplit(detail_url).path.strip("/").split("/", 1)[0]
            deadline = _parse_german_date(row.get("deadline", ""))
            jobs.append(
                Job(
                    reference=reference,
                    title=title,
                    employer=self.source.employer,
                    city=self.source.city,
                    postcode=self.source.postcode,
                    region="",
                    distance_km=self.source.distance_km,
                    published_date="",
                    updated_at="",
                    external_url="",
                    besoldungsgruppen=extract_besoldungsgruppen(
                        "Besoldungsgruppe " + row.get("compensation", "")
                    ),
                    application_deadline=deadline.isoformat() if deadline else "",
                    detail_url=detail_url,
                    source_key="direkt-tabelle",
                    source_name=self.source.name,
                    source_url=self.source.listing_url,
                )
            )
        return jobs


class _JobTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_row = False
        self.cell_key = ""
        self.cell_parts: list[str] = []
        self.row: dict[str, str] = {}
        self.rows: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "tr":
            self.in_row = True
            self.row = {}
        elif tag == "td" and self.in_row:
            class_name = attributes.get("class") or ""
            mapping = {
                "index-job-portal-title-link": "title",
                "index-job-portal-custom-select-multi-3": "compensation",
                "index-job-portal-application-deadline": "deadline",
            }
            self.cell_key = mapping.get(class_name, "")
            self.cell_parts = []
        elif tag == "a" and self.cell_key == "title":
            self.row["link"] = str(attributes.get("href") or "")

    def handle_data(self, data: str) -> None:
        if self.cell_key:
            self.cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self.cell_key:
            self.row[self.cell_key] = " ".join(self.cell_parts).strip()
            self.cell_key = ""
            self.cell_parts = []
        elif tag == "tr" and self.in_row:
            if self.row.get("title") and self.row.get("link"):
                self.rows.append(self.row)
            self.in_row = False
            self.row = {}


def extract_html_job_table(page_html: str) -> list[dict[str, str]]:
    parser = _JobTableParser()
    parser.feed(page_html)
    return parser.rows


class MeinCheckInMunicipalSource:
    def __init__(self, config: AppConfig, source: MeinCheckInSourceConfig) -> None:
        self.config = config
        self.source = source

    def fetch_jobs(self) -> list[Job]:
        page_html = _request_text(self.source.listing_url, self.config)
        parser = _PositionLinkParser(urlsplit(self.source.listing_url).path.split("/")[1])
        parser.feed(page_html)
        jobs: list[Job] = []
        for href, title in parser.links.items():
            if not _title_matches(title, self.config):
                continue
            detail_url = urljoin(self.source.listing_url, href)
            detail_html = _request_text(detail_url, self.config)
            reference_match = re.search(r"position-(\d+)", href)
            if not reference_match:
                continue
            jobs.append(
                Job(
                    reference=reference_match.group(1),
                    title=title,
                    employer=self.source.employer,
                    city=self.source.city,
                    postcode=self.source.postcode,
                    region="",
                    distance_km=self.source.distance_km,
                    published_date="",
                    updated_at="",
                    external_url="",
                    besoldungsgruppen=extract_besoldungsgruppen(detail_html),
                    application_deadline=extract_application_deadline(detail_html),
                    detail_url=detail_url,
                    source_key="direkt-check-in",
                    source_name=self.source.name,
                    source_url=self.source.listing_url,
                )
            )
        return jobs


class _PositionLinkParser(HTMLParser):
    def __init__(self, slug: str) -> None:
        super().__init__(convert_charrefs=True)
        self.pattern = re.compile(rf"/{re.escape(slug)}/position-\d+$")
        self.current_href = ""
        self.parts: list[str] = []
        self.links: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = str(dict(attrs).get("href") or "")
        if tag == "a" and self.pattern.search(href):
            self.current_href = href
            self.parts = []

    def handle_data(self, data: str) -> None:
        if self.current_href:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.current_href:
            title = " ".join(" ".join(self.parts).split())
            if title:
                self.links[self.current_href] = title
            self.current_href = ""
            self.parts = []


def _request_text(
    url: str,
    config: AppConfig,
    *,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> str:
    request_headers = {
        "User-Agent": "Mozilla/5.0 (compatible; Job-RSS-Geislingen/2.0)",
        "Accept": "text/html,application/xhtml+xml,application/rss+xml,application/json",
        "Accept-Encoding": "identity",
        "Accept-Language": "de-DE,de;q=0.9",
        **(headers or {}),
    }
    request = Request(url, data=data, headers=request_headers)
    last_error: Exception | None = None
    for attempt in range(1, config.request_retries + 1):
        try:
            with urlopen(request, timeout=config.request_timeout_seconds, context=context_for_url(url)) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, errors="replace")
        except (HTTPError, URLError, TimeoutError) as error:
            last_error = error
            if attempt < config.request_retries:
                time.sleep(0.5 * attempt)
    raise SourceError(f"Quelle konnte nicht geladen werden: {url}") from last_error


def _plain_text(value: str) -> str:
    value = unescape(value)
    value = re.sub(r"(?i)<br\s*/?>", " ", value)
    value = re.sub(r"<[^>]+>", " ", value)
    value = value.replace("\u00ad", "")
    return " ".join(value.split())


def _parse_german_date(value: str) -> date | None:
    normalized = " ".join(value.strip().replace(",", " ").split())
    for pattern in ("%d.%m.%Y", "%d. %m. %Y"):
        try:
            return datetime.strptime(normalized, pattern).date()
        except ValueError:
            pass
    match = re.search(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöüß]+)\s+(\d{4})", normalized)
    if not match:
        return None
    months = {
        "januar": 1,
        "februar": 2,
        "märz": 3,
        "maerz": 3,
        "april": 4,
        "mai": 5,
        "juni": 6,
        "juli": 7,
        "august": 8,
        "september": 9,
        "oktober": 10,
        "november": 11,
        "dezember": 12,
    }
    month = months.get(match.group(2).casefold())
    if not month:
        return None
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None


def _title_matches(title: str, config: AppConfig) -> bool:
    return any(re.search(pattern, title, re.IGNORECASE) for pattern in config.title_patterns)


def _clean_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _rss_dates(value: str) -> tuple[str, str]:
    try:
        parsed = parsedate_to_datetime(value)
        return parsed.date().isoformat(), parsed.isoformat()
    except (TypeError, ValueError):
        return "", ""


def _iso_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).date().isoformat()
    except ValueError:
        return ""
