from __future__ import annotations

import html
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.etree import ElementTree as ET

from .config import AppConfig
from .models import Job
from .source import build_search_url


ET.register_namespace("atom", "http://www.w3.org/2005/Atom")


def render_rss(jobs: list[Job], config: AppConfig, self_url: str) -> bytes:
    now = datetime.now(timezone.utc)
    source_url = build_search_url(
        "Sachbearbeiter", config.base_location, config.radius_km
    )
    root = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(root, "channel")
    _text(channel, "title", config.feed_title)
    _text(channel, "link", source_url)
    _text(channel, "description", config.feed_description)
    _text(channel, "language", "de-DE")
    _text(channel, "lastBuildDate", format_datetime(now))
    _text(channel, "ttl", str(config.cache_minutes))
    if self_url:
        atom_link = ET.SubElement(
            channel, "{http://www.w3.org/2005/Atom}link"
        )
        atom_link.set("href", self_url)
        atom_link.set("rel", "self")
        atom_link.set("type", "application/rss+xml")
    for job in jobs:
        item = ET.SubElement(channel, "item")
        _text(item, "title", f"{job.title} – {job.employer}")
        _text(item, "link", job.job_url)
        guid = _text(item, "guid", job.guid)
        guid.set("isPermaLink", "false")
        _text(item, "pubDate", _rss_date(job.published_date))
        _text(item, "category", "Kommunale Verwaltung")
        source = _text(item, "source", job.source_name)
        source.set("url", job.source_url or source_url)
        _text(item, "description", _description(job))

    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _description(job: Job) -> str:
    distance = (
        f"{job.distance_km:g} km"
        if job.distance_km is not None
        else "innerhalb 50 km laut Quellenfilter"
    )
    parts = [
        f"<p><strong>Arbeitgeber:</strong> {html.escape(job.employer)}</p>",
        f"<p><strong>Ort:</strong> {html.escape(job.location_label)}</p>",
        f"<p><strong>Entfernung:</strong> {html.escape(distance)} von Geislingen an der Steige</p>",
    ]
    if job.besoldungsgruppen:
        groups = ", ".join(job.besoldungsgruppen)
        parts.append(
            f"<p><strong>Besoldungsgruppe:</strong> {html.escape(groups)}</p>"
        )
    if job.application_deadline:
        parts.append(
            "<p><strong>Bewerbungsfrist:</strong> "
            f"{html.escape(_german_date(job.application_deadline))}</p>"
        )
    if job.published_date:
        parts.append(
            f"<p><strong>Veröffentlicht:</strong> {html.escape(job.published_date)}</p>"
        )
    parts.append(
        f"<p><strong>Quelle:</strong> {html.escape(job.source_name)}</p>"
    )
    parts.append(
        f'<p><a href="{html.escape(job.job_url, quote=True)}">Stellenanzeige öffnen</a></p>'
    )
    return "".join(parts)


def _rss_date(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        parsed = datetime.now(timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return format_datetime(parsed)


def _german_date(value: str) -> str:
    try:
        return datetime.fromisoformat(value).strftime("%d.%m.%Y")
    except ValueError:
        return value


def _text(parent: ET.Element, name: str, value: str) -> ET.Element:
    element = ET.SubElement(parent, name)
    element.text = value
    return element
