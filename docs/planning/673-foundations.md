# Plan zu Issue #673: Design Foundations

## Ziel und Abnahme

Die bestehenden Oberflächen erhalten ein gemeinsames, responsives visuelles Fundament aus dem vorhandenen Stitch-Projekt **Minimalist Fliegerlager Design System** (Projekt `10047472687122415544`). Diese PR schafft die wiederverwendbaren Design-Tokens und Bausteine für die anschließenden Admin-, Kiosk- und Legal-PRs.

## Umsetzung

- Stitch-Referenzen: die vorhandenen Admin-, Kiosk- und Legal-Screens in hell/dunkel sichten und konkret im PR-Text benennen; keine neue Designquelle einführen.
- Bestehende Templates, CSS und Vanilla-JS-Muster fortführen. Farb-, Typografie-, Abstands-, Fokus-, Radius- und Oberflächen-Tokens auf vorhandene Quellen abbilden; vorhandene Komponenten systematisch angleichen, keine neue Frontend-Abhängigkeit oder Framework.
- Grundbausteine für Navigation, Seitenkopf, Karten, Formulare, Tabellenaktionen, Hinweise und Dialoge responsiv vereinheitlichen. Vorhandene Authentifizierung, Feature Controls, Abrechnung und PWA-Verhalten erhalten.
- Ein repräsentatives Desktop- und Mobile-Screenshot aus der implementierten App mit synthetischen Daten in die PR aufnehmen.

## Abhängigkeiten und Prüfung

- Beginnt erst nach Merge von PR #660 und #663. Admin, Kiosk und Legal bauen danach sequenziell auf dieser PR auf.
- Bestehende visuelle Regressionen sowie Tastaturfokus, Formzustände, Kontrast, Überläufe und Browserkonsole prüfen. Screenshots für hell/dunkel sowie Desktop/Mobil ausweisen.
- Keine Issues schließen; #350, #348, #524 und #523 werden in der abschließenden Legal-/Accessibility-PR mit Evidenz abgeschlossen.
