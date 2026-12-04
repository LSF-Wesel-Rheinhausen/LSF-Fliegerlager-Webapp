# Plan zu Issue #673: Admin-Oberflächen

## Ziel und Abnahme

Die Verwaltungsseiten werden anhand der bestehenden Admin- und Reports-Screens im Stitch-Projekt `10047472687122415544` auf das gemeinsame Fundament aus dem Foundations-Paket zu Issue #673 gebracht. Alle bisher verfügbaren Admin-Seiten, Tabellen und Einstellungen bleiben vollständig bedienbar.

## Umsetzung

- Stitch-Referenzen im PR nennen: Admin-Übersicht, Tabellen/Listen, Einstellungen und Reports entsprechend der konkreten umgesetzten Screens.
- Gemeinsame Seitenköpfe, Navigation, Tabellen, Filter, Aktionen, Formulare, leere Zustände und Meldungen verwenden; auf Mobilgeräten Tabelleninhalte und Aktionen ohne horizontales Abschneiden zugänglich machen.
- Vorhandene Rollen-/Rechteprüfungen, URLs, Formulare, Geschäftslogik und Feature Controls beibehalten; Darstellung von Berechtigungsfehlern und Validierungsfehlern konsistent machen.
- Implementierte repräsentative Desktop- und Mobile-Screenshots mit ausschließlich synthetischen Platzhalterdaten beilegen.

## Abhängigkeiten und Prüfung

- Nach Foundations (#673); diese PR muss vor Kiosk- und Legal-Umsetzung gemergt sein.
- Relevante Admin- und Reports-Flows auf Desktop und Mobil sowie Tastaturbedienung und leere/Fehlerzustände prüfen. Bestehende Tests ergänzen, wo sich Verhalten ändert.
- Keine Issues schließen; Accessibility-Abnahmen und zugehörige Issues liegen in der finalen Legal-/Accessibility-PR.
