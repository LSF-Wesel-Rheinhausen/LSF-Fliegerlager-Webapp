# PR 668: Rechtliche Seiten und Footer

## Zusammenfassung

- Ergänzt globale, zunächst leere Impressums- und Datenschutzfelder mit Änderungszeitpunkt sowie einen Editor für globale Admins.
- Ergänzt optionale, klar als Arbeitsvorlagen markierte Beispieltexte. Platzhalter und installierungsabhängige Angaben müssen vor Veröffentlichung geprüft und ersetzt werden; die Vorlagen sind nicht vorausgefüllt.
- Schützt private und zentrale Kiosk-Seiten über die bestehenden PIN-Zugangs-Cookies und die bestehende Ablauf- und Widerrufsprüfung. Globale Admins dürfen die Seiten über die bestehende `is_admin`-Berechtigung öffnen.
- Ergänzt escaped Klartextausgabe, private `no-store`-Antworten sowie Footer- und Menülinks.

## Geänderte Bereiche

- Django-Modell, Formular, Views, URLs, Middleware-Ausnahme ausschließlich für globale Admins auf den beiden Rechtsseitenrouten und Migration.
- Admin- und Kiosk-Templates, responsives Styling und PWA-Cacheversion.
- Python- und Playwright-Regressionsfälle.

## Prüfung

- 11 fokussierte Python-Tests für Singleton-Leerzustand, Adminrechte, private/zentralen PIN-Zugriff, Ablauf/Widerruf, Escaping, Cacheheader und Eingabelimits bestanden; einschließlich PWA-Tests waren es 34 bestandene Tests.
- Ruff- und Formatprüfungen, mypy, Django-Systemcheck und Migrationsabgleich bestanden.
- Manuelle Playwright-Sichtprüfung des Editors bei 1280 px und 390 px in dunklem Modus sowie beider Kiosk-Rechtsseiten; kein horizontaler Überlauf, Vorschautext blieb Klartext.
- Vollständige Python-Prüfung: 2310 bestanden, 19 übersprungen. Browser-Gesamtlauf: 381 bestanden, 1 übersprungen, 5 zunächst fehlgeschlagen. Nach Korrektur der Navigation und Testabläufe: 42 gezielte Browsertests in Chromium, Firefox und WebKit bestanden; anschließend kein erneuter Browser-Gesamtlauf.
- Unabhängiges Review abgeschlossen. Abschließende Rechtsseiten-/PWA-Prüfung: 34 bestanden. Desktop-Kopfzeile mit 64 px und mobile Ansicht bei 390 px ohne Überlauf geprüft.

Es wurden keine realen Betreiberangaben, Anbieter oder Rechtstexte ergänzt.
