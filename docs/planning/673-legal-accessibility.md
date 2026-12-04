# Plan zu Issue #673: Legal und Accessibility-Abnahme

## Ziel und Abnahme

Die Legal-Seiten und ihre Bearbeitung werden anhand der vorhandenen Legal-Screens im Stitch-Projekt `10047472687122415544` in das Foundations-System integriert. Diese letzte Design-PR enthält außerdem die abschließende Accessibility- und Mail-Abnahme.

## Umsetzung

- Stitch-Referenzen im PR nennen: Legal-Seiten und Legal-Editor, inklusive umgesetzter hell/dunkel Varianten. Vorhandene Inhalte, Admin-Bearbeitungsrechte und Routen erhalten.
- Formfehler sichtbar und programmatisch mit Eingabefeldern verknüpfen; Fokus nach ungültigem Absenden sinnvoll setzen. Mail-Ausgaben und zugehörige Fehler-/Erfolgszustände auf lesbare, responsive und zugängliche Darstellung prüfen.
- Geänderte UI-Tokens, Kontrast und Tastaturbedienung abschließend prüfen; reduzierte Bewegung (`prefers-reduced-motion`) und persistentes High-Contrast samt Forced-Colors berücksichtigen.
- Desktop- und Mobile-Screenshots der implementierten Legal- und Editor-Oberflächen mit synthetischen Platzhalterdaten beilegen. Evidenz und konkrete Prüfergebnisse zu jedem geschlossenen Issue im PR aufführen.

## Abhängigkeiten und Prüfung

- Nach Foundations, Admin und Kiosk (#673); dies ist der abschließende Design-/Accessibility-PR.
- #350 (Abstände), #348 (Reduced Motion), #524 (persistentes High-Contrast einschließlich Forced Colors) und #523 (Formfehler und Meal-Mails) nur schließen, wenn die jeweilige Änderung umgesetzt und überprüfbar belegt ist.
- Flows bei Tastaturbedienung, hoher Kontrastdarstellung, reduzierter Bewegung, Mobilansicht, Formularfehlern und Mail-Darstellung verifizieren.
