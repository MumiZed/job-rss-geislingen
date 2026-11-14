"""Record a monthly snapshot of the publicly available feed health."""

import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen


STATUS_URL = "https://mumized.github.io/job-rss-geislingen/status.json"
OUTPUT = Path(__file__).resolve().parent.parent / "monitoring" / "letzter-feed-status.json"


def main() -> None:
    now = datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    if OUTPUT.exists():
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
        if previous.get("pruefmonat_utc") == month:
            print("Status für diesen Monat ist bereits dokumentiert.")
            return

    request = Request(STATUS_URL, headers={"User-Agent": "Job-RSS-Statuspruefung/1.0", "Cache-Control": "no-cache"})
    with urlopen(request, timeout=30) as response:
        status = json.load(response)
    if not isinstance(status, dict) or "refreshed_at" not in status or "ok" not in status:
        raise ValueError("Feed-Status hat ein unerwartetes Format")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps({"pruefmonat_utc": month, "geprueft_utc": now.isoformat(), "feed_status": status},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Feed-Status für {month} dokumentiert.")


if __name__ == "__main__":
    main()
