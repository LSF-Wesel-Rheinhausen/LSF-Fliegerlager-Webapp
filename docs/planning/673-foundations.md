# Plan zu Issue #673: Design Foundations

## Ziel und Abnahme

Die bestehenden Oberflächen erhalten ein gemeinsames, responsives visuelles Fundament aus dem vorhandenen Stitch-Projekt **Minimalist Fliegerlager Design System** (Projekt `10047472687122415544`). Diese PR schafft die wiederverwendbaren Design-Tokens und Bausteine für die anschließenden Admin-, Kiosk- und Legal-PRs.

## Umsetzung

- Die verwendeten Admin-, Kiosk- und Legal-Screens in Hell und Dunkel im vorhandenen Stitch-Projekt sichten und im PR mit ihren tatsächlichen Namen und Referenzen dokumentieren.
- Bestehende Templates, CSS und Vanilla-JS-Muster fortführen. Farb-, Typografie-, Abstands-, Fokus-, Radius- und Oberflächen-Tokens auf vorhandene Quellen abbilden; vorhandene Komponenten systematisch angleichen, keine neue Frontend-Abhängigkeit oder Framework.
- Grundbausteine für Navigation, Seitenkopf, Karten, Formulare, Tabellenaktionen, Hinweise und Dialoge responsiv vereinheitlichen. Vorhandene Authentifizierung, Feature Controls, Abrechnung und PWA-Verhalten erhalten.
- Ein repräsentatives Desktop- und Mobile-Screenshot aus der implementierten App mit synthetischen Daten in die PR aufnehmen.

## Reihenfolge

1. Nach den Abhängigkeiten `src/static/billing/app-v8.css` und `src/templates/includes/theme_toggle.html` als Token-/Theme-Basis erfassen; die Nutzung in `src/templates/base.html` und `src/templates/billing/kiosk_base.html` abgleichen.
2. Gemeinsame Oberflächenbausteine in `app-v8.css` und `src/static/billing/admin-redesign.css` vereinheitlichen; beide Basistemplates weiterverwenden und vorhandene Form-, Karten-, Tabellen- und Dialogmuster nicht durch neue Abhängigkeiten ersetzen.
3. Die gemeinsamen Bausteine anhand der bestehenden Admin-Navigation, Formulare und Tabellen in `src/templates/admin/base_site.html`, `src/templates/admin/index.html`, `src/templates/admin/change_list.html` und `src/static/billing/admin-mobile.css` prüfen. Die Neugestaltung einzelner Verwaltungsansichten folgt in #680.
4. Kiosk und Rechtliches auf der gemeinsamen Basis prüfen: `src/templates/billing/kiosk_base.html`, `src/templates/billing/legal_page.html` und `src/templates/billing/legal_page_settings.html`. Bedien- und PWA-Verhalten erhalten.
5. Bestehende E2E-Abdeckung aus der Matrix ausführen, fehlende Regressionstests ergänzen und synthetische Screenshots für hell/dunkel erstellen.

## Abnahmematrix

| Bereich und bestehende Quellen | Prüfung und Ansichten | Erwartetes Ergebnis |
| --- | --- | --- |
| Tokens/Theme: `app-v8.css`, `includes/theme_toggle.html`, `base.html`, `billing/kiosk_base.html` | `tests/e2e/fliegerlager.spec.js`: „Theme switch persists across kiosk and admin layouts“ sowie „Dark theme keeps contextual surfaces readable and responsive“; 1280×900 hell und 390×844 dunkel | Das gewählte Theme bleibt beim Wechsel zwischen Verwaltung und Kiosk aktiv; gemeinsame Flächen lesbar, Fokus sichtbar, kein Seitenüberlauf oder Browserfehler. |
| Admin: `admin/base_site.html`, `admin/index.html`, `admin/change_list.html`, `admin-redesign.css`, `admin-mobile.css` | `tests/e2e/admin_redesign.spec.js` und `tests/e2e/admin_mobile.spec.js`; 1280×800 hell, 390×844 dunkel sowie 844×390 mobil quer | Navigation und Aktionen per Tastatur erreichbar; Mobile Tabellen zeigen beschriftete Zeilenkarten mit denselben Aktionen wie auf dem Desktop, Bedienelemente überlappen nicht und erfüllen die vorhandenen 44-px-Touchziele. |
| Kiosk/Legal: `billing/kiosk_base.html`, `billing/legal_page.html`, `billing/legal_page_settings.html` | `tests/e2e/fliegerlager.spec.js` („Kiosk masonry and expense cards stay responsive and accessible“), `tests/e2e/accessibility_navigation_focus.spec.js`, `tests/e2e/legal_pages.spec.js`; 1280×900 hell und 390×844 dunkel | Karten, Formulare und Rechtstexte bleiben innerhalb des Viewports; Dialogfokus wird gesetzt und zurückgegeben; keine Überlappung, Seitenüberlauf oder Browserfehler. |

Für die gemeinsame Abnahme die Szenarien in beiden Themes auf 390×844, 768×1024, 1024×768 sowie bei 1280 und 1440 Pixeln Breite prüfen. Tastaturbedienung, 200 % Zoom, Fehlermeldungen und deaktivierte Bedienelemente einbeziehen. Dokumentierte Ergebnisse und Screenshots verwenden ausschließlich synthetische Daten.

## Abhängigkeiten und Prüfung

- Beginnt erst nach Merge von PR #660 und #663. Admin, Kiosk und Legal bauen danach sequenziell auf dieser PR auf.
- Bestehende visuelle Regressionen sowie Tastaturfokus, Formzustände, Kontrast, Überläufe und Browserkonsole prüfen. Screenshots für hell/dunkel sowie Desktop/Mobil ausweisen.
- Keine Issues schließen; #350, #348, #524 und #523 werden in der abschließenden Legal-/Accessibility-PR mit Evidenz abgeschlossen.
