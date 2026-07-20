from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Job:
    reference: str
    title: str
    employer: str
    city: str
    postcode: str
    region: str
    distance_km: float | None
    published_date: str
    updated_at: str
    external_url: str
    besoldungsgruppen: tuple[str, ...] = ()
    application_deadline: str = ""
    detail_url: str = ""
    source_key: str = "ba"
    source_name: str = "Bundesagentur für Arbeit – Jobsuche"
    source_url: str = "https://www.arbeitsagentur.de/jobsuche/"

    @property
    def ba_url(self) -> str:
        return f"https://www.arbeitsagentur.de/jobsuche/jobdetail/{self.reference}"

    @property
    def job_url(self) -> str:
        return self.detail_url or self.ba_url

    @property
    def guid(self) -> str:
        return f"{self.source_key}:{self.reference}"

    @property
    def location_label(self) -> str:
        parts = [part for part in (self.postcode, self.city) if part]
        return " ".join(parts) if parts else "Ort nicht angegeben"
