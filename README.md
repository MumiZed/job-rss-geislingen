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

## Dauerhaft über GitHub Pages veröffentlichen

Die Veröffentlichung ist unter `.github/workflows/publish-feed.yml`
vorbereitet. GitHub Actions erzeugt den Feed zweimal pro Stunde und stellt ihn
über GitHub Pages bereit. Der eigene Computer muss dafür nicht laufen.

1. Dieses Verzeichnis in ein GitHub-Repository hochladen.
2. Im Repository unter **Settings → Pages** als Quelle **GitHub Actions**
   auswählen, falls GitHub dies beim ersten Lauf noch nicht automatisch tut.
3. Den Workflow **Job-RSS aktualisieren und veröffentlichen** einmal manuell
   starten.

Danach lautet die dauerhafte Adresse normalerweise:

```text
https://BENUTZERNAME.github.io/REPOSITORY/jobs.xml
```

Für diesen einmaligen Veröffentlichungsschritt ist eine Anmeldung bei GitHub
und ein Repository erforderlich. Zugangsdaten werden vom Projekt weder
benötigt noch gespeichert.

Der öffentliche Tunnel kann gezielt beendet werden mit:

```powershell
powershell -ExecutionPolicy Bypass -File .\Stop-Public-Job-RSS.ps1
```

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
