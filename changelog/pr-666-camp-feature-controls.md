Ergänzt pro Lager steuerbare Teilnehmerfunktionen mit sicherem Katalog, lesbaren Historien und serverseitigen Sperren für private und zentrale Kioskaktionen. Optionale Push-Nachrichten werden bei Sperrung verworfen und vor Queue sowie Versand erneut geprüft.

## Review-Korrekturen

- Lädt zugehörige Push-Empfänger in Migration 0083 gemeinsam, um zusätzliche Abfragen pro Nachricht zu vermeiden.
- Synchronisiert Änderungen an Funktionsschaltern über die Lagersperre mit Buchungen und Stornierungen. Der Funktionsstatus wird innerhalb der Transaktion erneut geprüft, beim Stornieren anhand der gesperrten Buchung.
- Präzisiert Browserprüfungen für abgebrochene lokale Anfragen sowie Lager- und Kiosk-Navigation.
- Prüfung: 24 gezielte Python-Tests und 27 Browsertests in Chromium, Firefox und WebKit bestanden; Ruff, Formatierung, Django, Migrationsabgleich und mypy erfolgreich. Die vollständige Abnahme dieses Korrekturlaufs erfolgt durch CI/CD.

## Weitere Review-Korrekturen

- Beschränkt den Familienschalter auf die zugehörigen Dialoge; unabhängig aktivierte Buchungs-, Abrechnungs- und Anwesenheitsdialoge bleiben erreichbar.
- Bewahrt die endgültige Unterdrückung optionaler Push-Nachrichten auch beim Abschluss eines bereits laufenden Versandversuchs.
- Lädt Teilnehmerlager für Diensterinnerungen vorab statt pro Zuweisung.
- Erkennt ausschließlich nachgewiesene Firefox-Navigationsabbrüche für drei lokale CSS-/JavaScript-Dateien; andere Ladefehler bleiben sichtbar.
- Verifiziert: 29 gezielte Python-Tests, 8 Request-Filter-Tests und 18 Browsertests in Chromium, Firefox und WebKit erfolgreich. Ruff, Formatierung, Django, Migrationsabgleich und mypy grün; unabhängiges Review ohne Blocker. Komplettabnahme dieses Durchgangs durch CI/CD.

## Rendering-Korrekturen

- Entkoppelt die Check-in-Karte von der Essensphase: Check-in bleibt im vier Tage langen Vorbereitungs- und Nachlaufzeitraum sichtbar, wenn Anwesenheit aktiviert und Essen deaktiviert ist.
- Begrenzt Essens- und Familienaktionen auf zulässige Lagerphasen; die schreibgeschützte Abrechnung nach Lagerende bleibt erhalten.
- Prüfung: 67 gezielte Python-Tests und 18 Browserfälle in Chromium, Firefox und WebKit erfolgreich (15 im ersten Lauf, die drei korrigierten Vorlager-Erwartungen im gezielten Folgelauf). Ruff, Formatierung, Django, Migrationsabgleich und mypy grün; unabhängiges Review ohne Blocker. Komplettabnahme dieses Durchgangs durch CI/CD.

## Transaktions-Gates nach Rebase auf main

- Prüft die Partnersperre nach der Lagersperre erneut, bevor Partnerbuchungen oder Partner-Check-ins geändert werden.
- Prüft Anwesenheit nach der Lagersperre erneut für Check-in- und Legacy-Datumsänderungen; gesperrte Änderungen hinterlassen weder Buchungs-/Anwesenheitsänderungen noch Audit-Einträge.
- Erhöht den PWA-Cachestand auf 48 (Kiosk 49), da dieser Branch CSS-Assets gegenüber main ändert.
- Ordnet die Funktionsschalter-Migration als `0084` hinter der Rechtstext-Migration `0083` aus #668 ein.
- Geprüft: 7 gezielte Transaktionsfälle und 4 Migrations-/PWA-Fälle erfolgreich; weitere 150 Tests im fokussierten Vorlauf bestanden. Die sechs dort fehlgeschlagenen neuen Fälle wurden nach Korrektur ihres Datums-/Routing-Testaufbaus erfolgreich gezielt nachgeprüft. Ruff, Formatierung, Django, Migrationsabgleich und mypy grün; unabhängiges Review ohne Blocker. Die vollständige Abnahme des kombinierten Stands übernimmt CI/CD.

## Abschließende Korrekturen

- Prüft die Partnersperre nach dem Camp-Lock erneut für Einladungen und Annahmen. Ablehnen und Widerrufen bleiben auch bei deaktivierter Partnerfunktion möglich.
- Verwendet im Rechtstext-Browserfall die eindeutige ID des Camp-Enddatums statt des doppeldeutigen Labels „Ende“.
- Geprüft: 6 gezielte Python-Fälle für Einladung, Annahme, Ablehnung und Widerruf sowie 6 Rechtstext-Browserfälle in Chromium, Firefox und WebKit ohne Wiederholungen bestanden. Ruff, Formatierung, JavaScript-Syntax, Django und mypy grün. Vollständige Abnahme des neuen Heads durch CI/CD.

## Transaktions-Gates für Spenden, Familienverwaltung und Registrierung

- Prüft Spenden, Anlegen, PIN-Setzen und Deaktivieren von Familienmitgliedern sowie Selbstregistrierungen nach dem Camp-first-Lock erneut, bevor Gebühren, PINs, Teilnehmer oder Benachrichtigungen geschrieben werden.
- Fügt deterministische Regressionen mit tatsächlich geänderten Datenbank-Overrides nach der Anfrageprüfung hinzu; unabhängig davon bleibt die eigene PIN-Änderung verfügbar.
- Entfernt eine überschreibende, ungenutzte Profil-Funktionsprüfung.
- Prüfung dieses Korrekturlaufs: ausstehend; der fokussierte pytest-Lauf wird nach Review separat gestartet.

## Dienstplan-Freigaben unter Lagersperre

- Prüft die Dienstplan-Freigabe in der gemeinsamen Mutationssperre erneut, bevor Einzel-/Sammelanmeldung, Rücknahme, Tauschangebot oder Angebotswiderruf Zuordnungen verändern.
- Zehn Regressionen für privaten und zentralen Kiosk prüfen unveränderte Zuordnungen und Audit-Einträge bei zwischenzeitlichem Abschalten.
- Alle 48 Dienstplan-Tests einschließlich der zehn neuen Regressionen bestanden; Ruff, Formatprüfung, Django und mypy grün. Unabhängiges Review ohne Blocker. Die vollständige Abnahme des neuen Heads übernimmt CI/CD.

## Weitere Review-Korrekturen

- Prüft Profil- und Auslagenfreigaben erneut unter der Lagersperre, bevor Änderungen gespeichert oder Benachrichtigungen geplant werden.
- Sperrt bei administrativen Dienstzuweisungen zuerst das Lager und danach Teilnehmer und Dienst, passend zur Kiosk-Sperrreihenfolge.
- Regressionen decken zwischenzeitlich deaktivierte Funktionen sowie die Camp-first-Reihenfolge beim Hinzufügen und Entfernen ab.
