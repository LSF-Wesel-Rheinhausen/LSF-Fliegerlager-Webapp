# v0.2 PR-Reihenfolge und Abhängigkeiten

## Reihenfolge

1. **Bestehende PRs #660 und #663 wiederverwenden:** Playwright 1.65.1 und Gunicorn 27.0.1 Remediation gemäß den mitgelieferten Übergaben fertigstellen und mergen. #666 ist bereits gemergt. Keine doppelten PRs für diese Abhängigkeiten anlegen.
2. **Design Foundation #673**: Tokens und Komponenten; erst nach Merge von #660/#663.
3. **Admin #673**: nach Foundations.
4. **Kiosk #673**: nach Admin.
5. **Legal und Accessibility #673**: nach Kiosk; abschließende Evidenz und Issue-Abschlüsse.
6. **Consent/Upload #188**: eigenständiger Feature-PR nach Abschluss der vier Design-PRs; verwendet deren Komponenten.

Alle vier Design-PRs referenzieren Foundations und passende Stitch-Screens aus Projekt `10047472687122415544`. Je PR Desktop- und Mobile-Screenshots mit synthetischen Daten. Issues #350, #348, #524 und #523 ausschließlich in der finalen Legal-/Accessibility-PR schließen, nachdem die Arbeit nachgewiesen wurde. Die Folge-PRs hängen von **gemergten** Vorgängern ab; kein zyklisches Gate, wonach neue PRs vor ihrem Start geschlossen sein müssen.

## Bestehende technische Übergaben

- **#660 Playwright**: Übergabe `/tmp/lsf-pr660-remediation.md`. Der Workflow-Pin stimmt nicht mit dem Lockfile 1.65.1 überein; offizielle Registry-Digests und vorgesehener Fix sind dokumentiert. Ein Browser-Run vom 2026-12-03 (`20261203T102241Z-ec90082e004b`) schlug fehl: 4 Browserprüfungen bestanden, 2 WebKit-Prüfungen in `legal_pages.spec.js` (Zeilen 52 und 132) fehlgeschlagen. Im nächsten Chat zuerst vorhandene Logs diagnostizieren, dann nötige Korrektur/Smoke verifizieren und Branch auf aktuelles Main rebasen. Image-Guard, 30 Workflow-Tests und `npm ci` waren erfolgreich. Nicht als gemergt oder abgeschlossen darstellen.
- **#663 Gunicorn**: Übergabe `/tmp/lsf-pr663-remediation.md`. Der Parser-Guard wurde kompatibel zu 27.0.1 umgesetzt. Bisherige Evidenz: 34 fokussierte Parser-/Logging-Tests, Ruff und `git diff --check` bestanden. Patch/Branch-Änderungen sind noch nicht gemergt; volle Suite/Docker- und Merge-Prüfungen nicht als erledigt behandeln.

## Gemeinsame Schranken

- Neue Implementierung startet erst nach Merge beider bestehenden Remediation-PRs. PR #666 ist bereits gemergt (aktuelles Main laut Übergabe `35b7fb5`). Die dokumentierten fokussierten Tests sind Vorarbeit und kein Ersatz für die Prüfungen im finalen Branch/CI. Vorhandene uncommitted Änderungen an #660/#663 erhalten und nicht überschreiben.
- Design-PRs verwenden bestehende Django-Templates, CSS und Vanilla JS, ohne neues Framework oder ungeprüfte Abhängigkeiten; Authentifizierung, Feature Controls, Abrechnung und PWA-Verhalten bleiben erhalten.
- Consent ist eine neue Domänenfunktion: aktuelle Participant-Daten enthalten optionales Geburtsdatum und Status, aber kein bestehendes Consent-Modell. PR #188 benötigt daher Migrationen, Forms/Views/Services und Tests; keine externe Signatur- oder Speicherintegration voraussetzen.

## Verifikation und Veröffentlichung

Nur Planungshüllen: Draft, keine Implementierung und kein erfülltes Issue behaupten. Dokumentationscommit als tatsächlicher GitHub-Diff, keine Anwendungscodeänderung. Jede Hülle separat vom aktuellen main anlegen; vor Umsetzung nach Merge ihres Vorgängers auf main aktualisieren. Erst der fertig implementierte und geprüfte PR erhält passende Closes-Verweise.

Je Implementierungs-PR fokussierte Regressionen, Ruff/Format, Django, Migrationsabgleich, mypy und erforderliche Python-/Browserabnahme; die bisherige Ausnahme für fokussierte lokale Tests galt nur der vorherigen Fehlerkorrektur. Lange lokale Läufe einmal mit scripts/test-background.py starten, nicht pollen; beim nächsten Nutzeraufruf Ergebnis einmal lesen. Keine CI-Warteschleifen, kein lokales Docker, kein automatischer Merge. Umsetzung und unabhängiges Review delegieren; pro PR Budget 3 Agentenläufe, maximal 2 gleichzeitig, Luna Medium, keine Kontextforks und ein Review. Bei belegtem Mehrbedarf explizit freigeben lassen.

Designabnahme: 390×844, Tablet 768×1024 und 1024×768, Desktop 1280/1440 px, Hell/Dunkel, Tastatur, 200%-Zoom, klare Fehler-/Leer-/Ladezustände. Keine horizontal scrollende Gesamtseite; Tabellen mobil als beschriftete Zeilenkarten mit denselben Aktionen. Touch-Ziele mindestens 44 px. Fonts nur geprüft und lokal; keine neue Framework-Abhängigkeit. Geänderte PWA-Assets inklusive Cache-Version und Regressionen. Tatsächliche Screenshots je Design-PR, keine bloßen Stitch-Vorschauen.
