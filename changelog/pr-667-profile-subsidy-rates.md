# PR #667: Förderwerte im Jugendgruppenprofil

- Ergänzt eine schreibgeschützte Übersicht der eigenen Jugendgruppenfaktoren und der effektiven Förderung je anwendbarer Preisregel im Kioskprofil.
- Nutzt die vorhandene Förderberechnung und hält Familienprofile strikt von den Fördersätzen des Zahlungskontos getrennt.
- Geänderte Dateien: `src/billing/services.py`, `src/billing/profile_views.py`, `src/templates/billing/kiosk_profile.html`, `tests/test_kiosk_profile_subsidy.py`, `tests/e2e/kiosk_profile_subsidy.spec.js`, `docs/plans/issue-363-profile-subsidy-rates.md`.
- Kioskprofile zeigen bei Lagerpauschalen nur die zur Rolle und Aufenthaltsdauer passende Preisregel. Fehlt diese, greift wie bei der Abrechnung die allgemeine Ersatzregel; andere Preisregeln bleiben unverändert.
- Abschließende Prüfung der Review-Korrektur: 2313 Python-Tests bestanden, 19 übersprungen; 383 Browsertests bestanden, 1 übersprungen. Darunter 14 gezielte Python-Tests für das Förderprofil.
- Ruff, Formatierung, Django-Check, Migrationsabgleich und mypy erfolgreich. Unabhängiges Review einschließlich der gemeinsamen Auswahl für Abrechnung und Profil abgeschlossen.
