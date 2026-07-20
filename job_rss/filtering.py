from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .config import AppConfig
from .models import Job


_GENDER_MARKERS = re.compile(
    r"(?:\(|\[)?\s*[mwdivx]{1,2}\s*[/|*:_-]\s*[mwdivx/|*:_-]+\s*(?:\)|\])?",
    re.IGNORECASE,
)
_FEMININE_SUFFIX = re.compile(r"[/*:_-]-?in(?:nen)?\b", re.IGNORECASE)
_NON_WORDS = re.compile(r"[^a-z0-9äöüß]+", re.IGNORECASE)


def filter_jobs(
    jobs: list[Job],
    config: AppConfig,
    *,
    require_besoldungsgruppe: bool = True,
    today: date | None = None,
) -> list[Job]:
    current_date = today or _berlin_today()
    title_patterns = [re.compile(pattern, re.IGNORECASE) for pattern in config.title_patterns]
    employer_patterns = [
        re.compile(pattern, re.IGNORECASE)
        for pattern in config.municipal_employer_patterns
    ]
    deny_patterns = [
        re.compile(pattern, re.IGNORECASE) for pattern in config.employer_deny_patterns
    ]
    allowlist = {_normalize_text(name) for name in config.employer_allowlist}
    allowed_besoldungsgruppen = {
        group.upper().replace(" ", "")
        for group in config.allowed_besoldungsgruppen
    }

    selected: list[Job] = []
    for job in jobs:
        if job.distance_km is not None and job.distance_km > config.radius_km:
            continue
        if job.application_deadline:
            try:
                if date.fromisoformat(job.application_deadline) < current_date:
                    continue
            except ValueError:
                continue
        if not any(pattern.search(job.title) for pattern in title_patterns):
            continue
        if any(pattern.search(job.employer) for pattern in deny_patterns):
            continue
        employer_allowed = _normalize_text(job.employer) in allowlist or any(
            pattern.search(job.employer) for pattern in employer_patterns
        )
        if not employer_allowed:
            continue
        if require_besoldungsgruppe and allowed_besoldungsgruppen:
            job_groups = {
                group.upper().replace(" ", "") for group in job.besoldungsgruppen
            }
            if not job_groups.intersection(allowed_besoldungsgruppen):
                continue
        selected.append(job)

    selected.sort(
        key=lambda job: (
            job.published_date,
            job.updated_at,
            -(job.distance_km if job.distance_km is not None else 9999),
        ),
        reverse=True,
    )
    if config.deduplicate_similar:
        selected = _deduplicate_similar(selected)
    return selected


def _deduplicate_similar(jobs: list[Job]) -> list[Job]:
    positions: dict[tuple[str, str, str], int] = {}
    unique: list[Job] = []
    for job in jobs:
        signature = (
            _normalize_title(job.title),
            _normalize_text(job.postcode),
            _normalize_text(job.city),
        )
        existing_position = positions.get(signature)
        if existing_position is not None:
            existing = unique[existing_position]
            if _source_priority(job) > _source_priority(existing):
                unique[existing_position] = job
            continue
        positions[signature] = len(unique)
        unique.append(job)
    return unique


def _source_priority(job: Job) -> int:
    if job.source_key.startswith("direkt-"):
        return 3
    if job.source_key in {"interamt", "service-bund"}:
        return 2
    return 1


def _berlin_today() -> date:
    try:
        return datetime.now(ZoneInfo("Europe/Berlin")).date()
    except ZoneInfoNotFoundError:
        return date.today()


def _normalize_title(value: str) -> str:
    without_markers = _GENDER_MARKERS.sub(" ", value)
    without_suffix = _FEMININE_SUFFIX.sub("", without_markers)
    return _normalize_text(without_suffix)


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return _NON_WORDS.sub(" ", normalized).strip()
