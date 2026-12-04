# Plan zu Issue #673: Kiosk-Oberflächen

## Ziel und Abnahme

Private, zentrale und Tablet-Kiosk-Flows werden an den vorhandenen Kiosk-Screens im Stitch-Projekt `10047472687122415544` und am Foundations-Fundament ausgerichtet. Anmeldung, Buchungen und bestehende Schutzmechanismen behalten ihr Verhalten.

## Umsetzung

- Stitch-Referenzen im PR nennen: Screens für private, zentrale und Tablet-Kiosk-Flows sowie die jeweils verwendeten hellen/dunklen Varianten.
- Alle Kiosk-Seiten und Zustände einschließlich Navigation, Auswahl, Bestätigung, Fehlern und leerer Ergebnisse konsistent umsetzen; Touch-Ziele, Lesbarkeit und schmale Viewports berücksichtigen.
- Bestehende Authentifizierung, Kiosk-Modi, Berechtigungsgrenzen, Abrechnung und Feature Controls erhalten. Keine direkte Umgehung serverseitiger Berechtigungsprüfungen durch UI-Änderungen.
- Implementierte repräsentative Desktop- und Mobile-Screenshots mit ausschließlich synthetischen Daten beilegen; Tablet-Viewport zusätzlich zeigen, wo er den jeweiligen Flow belegt.

## Abhängigkeiten und Prüfung

- Nach Admin (#673); vor Legal-/Accessibility-Abnahme.
- Repräsentative Flows für private/zentral und Tablet mit Erfolgs-, Abbruch- und Fehlerzuständen prüfen, inklusive Tastaturbedienung, Touch, Überläufen und fehlgeschlagenen Requests.
- Keine Issues schließen; #350, #348, #524 und #523 erst nach vollständiger Evidenz in der abschließenden PR schließen.
