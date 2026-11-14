# Job-RSS Geislingen

Dieser Dienst erzeugt einen RSS-2.0-Feed für kommunale Verwaltungsstellen mit
ausdrücklich genannter Besoldungsgruppe A8 oder A9 im Umkreis von 50 km um
Geislingen an der Steige. Er berücksichtigt Sachbearbeitung,
Verwaltungsfachangestellte, Leistungssachbearbeitung und Mitarbeitende in der
Verwaltung. Bewerbungsfristen werden angezeigt; abgelaufene Stellen werden
entfernt.

## Starten

Voraussetzung ist Python 3. Es sind keine zusätzlichen Pakete und keine
Zugangsdaten nötig.

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-Job-RSS.ps1
```

Danach lautet die Feed-Adresse:

```text
http://127.0.0.1:8787/jobs.xml
```

Diese Adresse in einen lokalen RSS-Reader eintragen. Der Dienst muss laufen,
damit der Reader den Feed abrufen kann. Die Startseite ist unter
`http://127.0.0.1:8787/` erreichbar.

Cloud-Dienste wie Feedly oder Inoreader können eine Adresse auf `127.0.0.1`
nicht erreichen. Dafür muss der Dienst auf einem erreichbaren Heimserver/NAS
oder Webserver betrieben werden.

## Temporär öffentlich erreichbar machen

Online-Viewer können `127.0.0.1` grundsätzlich nicht erreichen. Die offiziell
signierte `cloudflared.exe` liegt bereits unter `tools\cloudflared.exe`. Damit
lässt sich ein temporärer HTTPS-Tunnel starten:

```powershell
powershell -ExecutionPolicy Bypass -File .\Start-Public-Job-RSS.ps1
```

Cloudflare zeigt anschließend eine zufällige Adresse wie
`https://beispiel.trycloudflare.com` an. Für den RSS-Reader muss `/jobs.xml`
angehängt werden. Die Adresse funktioniert nur, solange das Tunnel-Fenster
und der lokale Feed laufen. Für eine dauerhafte Feed-Adresse ist ein
reguläres Hosting oder ein benannter Tunnel mit eigener Domain erforderlich.

## Dauerhafte öffentliche Feed-Adresse

Der Feed ist über GitHub Pages veröffentlicht:

```text
https://mumized.github.io/job-rss-geislingen/jobs.xml
```

Das öffentliche Repository ist unter
`https://github.com/MumiZed/job-rss-geislingen` erreichbar. Der Workflow
`.github/workflows/publish-feed.yml` erzeugt den Feed zweimal pro Stunde neu
und veröffentlicht ihn automatisch. Der eigene Computer muss dafür nicht
laufen. Zugangsdaten werden vom Projekt weder benötigt noch gespeichert.

Der öffentliche Tunnel kann gezielt beendet werden mit:

```powershell
powershell -ExecutionPolicy Bypass -File .\Stop-Public-Job-RSS.ps1
```

Der [Status auf der Startseite](https://mumized.github.io/job-rss-geislingen/)
zeigt die letzte Aktualisierung und warnt, wenn einzelne Quellen nicht
erreichbar waren oder der Feed länger als 24 Stunden nicht aktualisiert wurde.
GitHub kann geplante Workflows bei 60 Tagen ohne Repository-Aktivität
deaktivieren. Geplante Läufe können sich außerdem verzögern; die
Aktualisierungszeiten sind daher nicht garantiert.

Der separate Workflow `monatlicher-status.yml` dokumentiert monatlich den
öffentlichen Feed-Status im Repository und erzeugt dabei Repository-Aktivität.
Er versucht die Prüfung zweimal monatlich. Damit soll die automatische
Inaktivitätsabschaltung vermieden werden; GitHub garantiert jedoch nicht,
dass diese Bot-Aktivität den Inaktivitätszähler in jedem Fall zurücksetzt.
Bei Ausfällen des Zeitplans ist die Warnung auf der Startseite weiterhin
maßgeblich. Für diesen Workflow wird ausschließlich das kurzlebige,
repositorygebundene GitHub-Token mit Schreibzugriff auf Inhalte verwendet.

## Einmalige XML-Datei erzeugen

```powershell
powershell -ExecutionPolicy Bypass -File .\Feed-jetzt-erzeugen.ps1
```

Die Datei wird unter `output\jobs.xml` abgelegt.

## Filter

Die Einstellungen stehen in `config.json`:

- Ausgangsort: Geislingen an der Steige
- Radius: 50 km Luft-/Suchentfernung laut Bundesagentur für Arbeit
- Tätigkeit: Titel enthält `sachbearbeit`, `verwaltungsfachangestellt`,
  `leistungssachbearbeit` oder sowohl `mitarbeit` als auch `verwalt`
- Besoldung: Detailanzeige nennt ausdrücklich A8 oder A9; reine
  TVöD-Entgeltgruppen und nur indirekte Angaben wie „bis A12“ reichen nicht aus
- Arbeitgeber: Stadt, Stadtverwaltung, Gemeinde, Gemeindeverwaltung,
  Landkreis, Landratsamt oder ein vergleichbarer kommunaler Verband
- Ausgeschlossen: kommunale Unternehmen wie Stadtwerke, wenn sie nicht
  ausdrücklich in `employer_allowlist` aufgenommen werden
- Aktualisierung: höchstens alle 30 Minuten
- Frist: Stellen mit einer Bewerbungsfrist vor dem heutigen Datum in der
  Zeitzone Europe/Berlin werden entfernt; der letzte Bewerbungstag bleibt
  eingeschlossen

Grenzfälle können über `employer_allowlist` ergänzt oder mit
`employer_deny_patterns` ausgeschlossen werden.

## Quelle und Grenzen

Der Feed kombiniert mehrere öffentlich erreichbare Original- und
Verwaltungsquellen:

- Jobsuche der Bundesagentur für Arbeit
- offizieller Stellen-RSS von service.bund.de einschließlich gekennzeichneter
  Interamt-Importe
- direktes Karriereportal der Stadt Geislingen an der Steige
- direktes Bewerbungsportal der Stadt Ulm
- direktes Bewerbungsportal der Stadt Göppingen

Der Dienst speichert keine Cookies oder Zugangsdaten. Die in `config.json`
eingetragene BITE-Kennung ist ein öffentlich im städtischen Stellenportal
ausgelieferter Leseschlüssel und kein persönliches Geheimnis. Ändert eine
Quelle ihren Seitenaufbau, muss der jeweilige Parser gegebenenfalls angepasst
werden. Der lokale Server liefert bei einem vollständigen vorübergehenden
Quellenfehler den letzten erfolgreichen Feed weiter; Fehler einzelner Quellen
werden unter `/health` separat ausgewiesen.

## Tests

```powershell
python -m unittest discover -s tests -v
```
