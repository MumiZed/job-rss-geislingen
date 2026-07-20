from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class BiteSourceConfig:
    name: str
    listing_url: str
    api_key: str
    channel: int
    distance_km: float | None


@dataclass(frozen=True, slots=True)
class HtmlTableSourceConfig:
    name: str
    listing_url: str
    employer: str
    city: str
    postcode: str
    distance_km: float | None


@dataclass(frozen=True, slots=True)
class MeinCheckInSourceConfig:
    name: str
    listing_url: str
    employer: str
    city: str
    postcode: str
    distance_km: float | None


@dataclass(frozen=True, slots=True)
class AppConfig:
    feed_title: str
    feed_description: str
    base_location: str
    radius_km: float
    search_queries: tuple[str, ...]
    title_patterns: tuple[str, ...]
    municipal_employer_patterns: tuple[str, ...]
    employer_allowlist: tuple[str, ...]
    employer_deny_patterns: tuple[str, ...]
    allowed_besoldungsgruppen: tuple[str, ...]
    service_bund_enabled: bool
    service_bund_location: str
    service_bund_opengeo_id: str
    service_bund_queries: tuple[str, ...]
    bite_sources: tuple[BiteSourceConfig, ...]
    html_table_sources: tuple[HtmlTableSourceConfig, ...]
    mein_check_in_sources: tuple[MeinCheckInSourceConfig, ...]
    deduplicate_similar: bool
    cache_minutes: int
    request_timeout_seconds: int
    request_retries: int
    max_pages_per_query: int
    max_parallel_requests: int
    host: str
    port: int

    @classmethod
    def load(cls, path: str | Path) -> "AppConfig":
        config_path = Path(path)
        with config_path.open("r", encoding="utf-8") as handle:
            raw: dict[str, Any] = json.load(handle)

        config = cls(
            feed_title=_required_text(raw, "feed_title"),
            feed_description=_required_text(raw, "feed_description"),
            base_location=_required_text(raw, "base_location"),
            radius_km=float(raw.get("radius_km", 50)),
            search_queries=_text_tuple(raw, "search_queries"),
            title_patterns=_text_tuple(raw, "title_patterns"),
            municipal_employer_patterns=_text_tuple(
                raw, "municipal_employer_patterns"
            ),
            employer_allowlist=_text_tuple(raw, "employer_allowlist", required=False),
            employer_deny_patterns=_text_tuple(
                raw, "employer_deny_patterns", required=False
            ),
            allowed_besoldungsgruppen=_text_tuple(
                raw, "allowed_besoldungsgruppen", required=False
            ),
            service_bund_enabled=bool(raw.get("service_bund_enabled", True)),
            service_bund_location=str(
                raw.get("service_bund_location", raw.get("base_location", ""))
            ).strip(),
            service_bund_opengeo_id=str(
                raw.get("service_bund_opengeo_id", "")
            ).strip(),
            service_bund_queries=_text_tuple(
                raw, "service_bund_queries", required=False
            ),
            bite_sources=_bite_sources(raw.get("bite_sources", [])),
            html_table_sources=_html_table_sources(
                raw.get("html_table_sources", [])
            ),
            mein_check_in_sources=_mein_check_in_sources(
                raw.get("mein_check_in_sources", [])
            ),
            deduplicate_similar=bool(raw.get("deduplicate_similar", True)),
            cache_minutes=int(raw.get("cache_minutes", 30)),
            request_timeout_seconds=int(raw.get("request_timeout_seconds", 25)),
            request_retries=int(raw.get("request_retries", 2)),
            max_pages_per_query=int(raw.get("max_pages_per_query", 3)),
            max_parallel_requests=int(raw.get("max_parallel_requests", 4)),
            host=str(raw.get("host", "127.0.0.1")),
            port=int(raw.get("port", 8765)),
        )
        config.validate()
        return config

    def validate(self) -> None:
        if not 0 < self.radius_km <= 200:
            raise ValueError("radius_km muss zwischen 0 und 200 liegen")
        if self.cache_minutes < 1:
            raise ValueError("cache_minutes muss mindestens 1 sein")
        if self.request_timeout_seconds < 1:
            raise ValueError("request_timeout_seconds muss mindestens 1 sein")
        if self.request_retries < 1:
            raise ValueError("request_retries muss mindestens 1 sein")
        if self.max_pages_per_query < 1:
            raise ValueError("max_pages_per_query muss mindestens 1 sein")
        if not 1 <= self.max_parallel_requests <= 8:
            raise ValueError("max_parallel_requests muss zwischen 1 und 8 liegen")
        if not 1 <= self.port <= 65535:
            raise ValueError("port muss zwischen 1 und 65535 liegen")
        if self.service_bund_enabled and (
            not self.service_bund_location
            or not self.service_bund_opengeo_id
            or not self.service_bund_queries
        ):
            raise ValueError(
                "Für service.bund.de werden Ort, OpenGeo-ID und Suchbegriffe benötigt"
            )
        invalid_groups = [
            group
            for group in self.allowed_besoldungsgruppen
            if not group.upper().replace(" ", "").startswith("A")
            or not group.upper().replace(" ", "")[1:].isdigit()
        ]
        if invalid_groups:
            raise ValueError(
                "allowed_besoldungsgruppen enthält ungültige Werte: "
                + ", ".join(invalid_groups)
            )


def _required_text(raw: dict[str, Any], key: str) -> str:
    value = str(raw.get(key, "")).strip()
    if not value:
        raise ValueError(f"{key} darf nicht leer sein")
    return value


def _text_tuple(
    raw: dict[str, Any], key: str, *, required: bool = True
) -> tuple[str, ...]:
    value = raw.get(key, [])
    if not isinstance(value, list):
        raise ValueError(f"{key} muss eine Liste sein")
    result = tuple(str(item).strip() for item in value if str(item).strip())
    if required and not result:
        raise ValueError(f"{key} darf nicht leer sein")
    return result


def _bite_sources(value: Any) -> tuple[BiteSourceConfig, ...]:
    rows = _object_list(value, "bite_sources")
    return tuple(
        BiteSourceConfig(
            name=_item_text(row, "name"),
            listing_url=_item_text(row, "listing_url"),
            api_key=_item_text(row, "api_key"),
            channel=int(row.get("channel", 0)),
            distance_km=_optional_float(row.get("distance_km")),
        )
        for row in rows
    )


def _html_table_sources(value: Any) -> tuple[HtmlTableSourceConfig, ...]:
    rows = _object_list(value, "html_table_sources")
    return tuple(
        HtmlTableSourceConfig(
            name=_item_text(row, "name"),
            listing_url=_item_text(row, "listing_url"),
            employer=_item_text(row, "employer"),
            city=_item_text(row, "city"),
            postcode=str(row.get("postcode", "")).strip(),
            distance_km=_optional_float(row.get("distance_km")),
        )
        for row in rows
    )


def _mein_check_in_sources(value: Any) -> tuple[MeinCheckInSourceConfig, ...]:
    rows = _object_list(value, "mein_check_in_sources")
    return tuple(
        MeinCheckInSourceConfig(
            name=_item_text(row, "name"),
            listing_url=_item_text(row, "listing_url"),
            employer=_item_text(row, "employer"),
            city=_item_text(row, "city"),
            postcode=str(row.get("postcode", "")).strip(),
            distance_km=_optional_float(row.get("distance_km")),
        )
        for row in rows
    )


def _object_list(value: Any, key: str) -> list[dict[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"{key} muss eine Liste von Objekten sein")
    return value


def _item_text(row: dict[str, Any], key: str) -> str:
    value = str(row.get(key, "")).strip()
    if not value:
        raise ValueError(f"Quellenfeld {key} darf nicht leer sein")
    return value


def _optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    return float(value)
