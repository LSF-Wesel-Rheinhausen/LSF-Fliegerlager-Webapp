Ergänzt pro Lager steuerbare Teilnehmerfunktionen mit sicherem Katalog, lesbaren Historien und serverseitigen Sperren für private und zentrale Kioskaktionen. Optionale Push-Nachrichten werden bei Sperrung verworfen und vor Queue sowie Versand erneut geprüft.

## Review-Korrekturen

- Lädt zugehörige Push-Empfänger in Migration 0083 gemeinsam, um zusätzliche Abfragen pro Nachricht zu vermeiden.
- Synchronisiert Änderungen an Funktionsschaltern über die Lagersperre mit Buchungen und Stornierungen. Der Funktionsstatus wird innerhalb der Transaktion erneut geprüft, beim Stornieren anhand der gesperrten Buchung.
- Präzisiert Browserprüfungen für abgebrochene lokale Anfragen sowie Lager- und Kiosk-Navigation.
- Prüfung: 24 gezielte Python-Tests und 27 Browsertests in Chromium, Firefox und WebKit bestanden; Ruff, Formatierung, Django, Migrationsabgleich und mypy erfolgreich. Die vollständige Abnahme dieses Korrekturlaufs erfolgt durch CI/CD.
