from __future__ import annotations

import argparse
import json
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from job_rss.config import AppConfig
from job_rss.service import FeedService


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CONFIG = PROJECT_DIR / "config.json"


def make_handler(service: FeedService):
    class JobFeedHandler(BaseHTTPRequestHandler):
        server_version = "JobRSS/1.0"

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/index.html"):
                self._send_homepage()
                return
            if parsed.path == "/health":
                self._send_json(service.status)
                return
            if parsed.path == "/jobs.xml":
                force = parse_qs(parsed.query).get("refresh") == ["1"]
                self._send_feed(force=force)
                return
            self.send_error(HTTPStatus.NOT_FOUND, "Nicht gefunden")

        def _send_feed(self, *, force: bool) -> None:
            host = self.headers.get("Host", f"{service.config.host}:{service.config.port}")
            forwarded_scheme = self.headers.get("X-Forwarded-Proto", "http")
            scheme = forwarded_scheme.split(",", 1)[0].strip() or "http"
            self_url = f"{scheme}://{host}/jobs.xml"
            try:
                result = service.render(self_url, force=force)
            except Exception as error:
                self.send_error(
                    HTTPStatus.BAD_GATEWAY,
                    f"Stellenquelle vorübergehend nicht erreichbar: {error}",
                )
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(result.content)))
            self.send_header(
                "Cache-Control", f"public, max-age={service.config.cache_minutes * 60}"
            )
            self.send_header("X-Job-Count", str(result.job_count))
            self.send_header("X-Feed-Stale", str(result.stale).lower())
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(result.content)

        def _send_homepage(self) -> None:
            body = f"""<!doctype html>
<html lang="de"><meta charset="utf-8"><title>Job-RSS Geislingen</title>
<style>body{{font:18px/1.55 system-ui;max-width:760px;margin:4rem auto;padding:0 1.25rem;color:#17202a}}code{{background:#eef2f5;padding:.15rem .35rem;border-radius:.25rem}}a{{color:#075ea8}}</style>
<h1>Kommunale Sachbearbeitung</h1>
<p>RSS-Feed für Stellen im Umkreis von {service.config.radius_km:g} km um {service.config.base_location}.</p>
<p><a href="/jobs.xml">RSS-Feed öffnen</a></p>
<p>Feed-Adresse für den RSS-Reader: <code>http://{service.config.host}:{service.config.port}/jobs.xml</code></p>
<p><a href="/health">Status anzeigen</a></p>
</html>""".encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, data: dict[str, object]) -> None:
            body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            print(f"{self.address_string()} - {format % args}")

    return JobFeedHandler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Lokaler RSS-Feed für kommunale Jobs")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument(
        "--once",
        metavar="DATEI",
        type=Path,
        help="Feed einmalig als XML-Datei schreiben und Server nicht starten",
    )
    parser.add_argument(
        "--self-url",
        help="Öffentliche Feed-Adresse für den RSS-Selbstverweis",
    )
    parser.add_argument(
        "--status-file", type=Path,
        help="Status und Quellenfehler als JSON-Datei speichern",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = AppConfig.load(args.config)
    service = FeedService(config)

    if args.once:
        output_path = args.once.resolve()
        result = service.render(args.self_url or output_path.as_uri(), force=True)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(result.content)
        if args.status_file:
            args.status_file.parent.mkdir(parents=True, exist_ok=True)
            args.status_file.write_text(
                json.dumps(service.status, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        print(f"{result.job_count} Stellen in {output_path}")
        for source_error in service.source_errors:
            print(f"Warnung: {source_error}")
        return 0

    host = args.host or config.host
    port = args.port or config.port
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"Job-RSS läuft: http://{host}:{port}/jobs.xml")
    print("Beenden mit Strg+C")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nJob-RSS beendet.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
