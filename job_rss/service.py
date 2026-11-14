from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from .config import AppConfig
from .feed import render_rss
from .filtering import filter_jobs
from .source import (
    BiteMunicipalSource,
    BundesagenturSource,
    HtmlTableMunicipalSource,
    MeinCheckInMunicipalSource,
    ServiceBundSource,
    SourceError,
)


@dataclass(frozen=True, slots=True)
class FeedResult:
    content: bytes
    job_count: int
    stale: bool
    refreshed_at: str


class FeedService:
    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self.ba_source = BundesagenturSource(config)
        self.additional_sources: list[tuple[str, object]] = []
        if config.service_bund_enabled:
            self.additional_sources.append(("service.bund.de / Interamt", ServiceBundSource(config)))
        self.additional_sources.extend(
            (source.name, BiteMunicipalSource(config, source))
            for source in config.bite_sources
        )
        self.additional_sources.extend(
            (source.name, HtmlTableMunicipalSource(config, source))
            for source in config.html_table_sources
        )
        self.additional_sources.extend(
            (source.name, MeinCheckInMunicipalSource(config, source))
            for source in config.mein_check_in_sources
        )
        self._lock = threading.Lock()
        self._cached: FeedResult | None = None
        self._expires_at = 0.0
        self.last_error = ""
        self.source_errors: list[str] = []

    def render(self, self_url: str, *, force: bool = False) -> FeedResult:
        if not force and self._cached is not None and time.monotonic() < self._expires_at:
            return self._cached

        with self._lock:
            if (
                not force
                and self._cached is not None
                and time.monotonic() < self._expires_at
            ):
                return self._cached
            try:
                collected_jobs = []
                source_errors: list[str] = []
                successful_sources = 0
                try:
                    candidates = filter_jobs(
                        self.ba_source.fetch_jobs(),
                        self.config,
                        require_besoldungsgruppe=False,
                    )
                    collected_jobs.extend(
                        self.ba_source.fetch_job_details(candidates)
                    )
                    successful_sources += 1
                except Exception as error:
                    source_errors.append(f"Bundesagentur für Arbeit: {error}")
                finally:
                    source_errors.extend(
                        f"Bundesagentur für Arbeit: {error}"
                        for error in getattr(self.ba_source, "errors", [])
                    )

                for source_name, source in self.additional_sources:
                    try:
                        collected_jobs.extend(source.fetch_jobs())
                        successful_sources += 1
                    except Exception as error:
                        source_errors.append(f"{source_name}: {error}")
                    finally:
                        source_errors.extend(
                            f"{source_name}: {error}"
                            for error in getattr(source, "errors", [])
                        )

                if successful_sources == 0:
                    raise SourceError("Keine Stellenquelle war erreichbar")

                jobs = filter_jobs(collected_jobs, self.config)
                refreshed_at = datetime.now(timezone.utc).isoformat()
                result = FeedResult(
                    content=render_rss(jobs, self.config, self_url),
                    job_count=len(jobs),
                    stale=False,
                    refreshed_at=refreshed_at,
                )
                self._cached = result
                self._expires_at = time.monotonic() + self.config.cache_minutes * 60
                self.last_error = ""
                self.source_errors = source_errors
                return result
            except Exception as error:
                self.last_error = str(error)
                if self._cached is not None:
                    return FeedResult(
                        content=self._cached.content,
                        job_count=self._cached.job_count,
                        stale=True,
                        refreshed_at=self._cached.refreshed_at,
                    )
                raise

    @property
    def status(self) -> dict[str, object]:
        cached = self._cached
        return {
            "ok": cached is not None and not self.last_error and not self.source_errors,
            "job_count": cached.job_count if cached else 0,
            "refreshed_at": cached.refreshed_at if cached else None,
            "last_error": self.last_error or None,
            "source_errors": self.source_errors,
            "cache_minutes": self.config.cache_minutes,
        }
