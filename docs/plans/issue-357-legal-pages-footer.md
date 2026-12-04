# Issue #357: Rechtliche Seiten und Footer-Verlinkung

**Status:** Implementiert und lokal abgenommen; unabhängiges Review abgeschlossen. Bereit für Review.
**Issue:** Closes #357

## Ziel und Umfang

Admin- und Kiosk-Oberflächen erhalten den Footer-Text **„Built with love by Jan Sellerbeck 🦫“** sowie getrennte Links zu Impressum und Datenschutz. Auf Desktop stehen die Links im Footer, auf Mobilgeräten im jeweiligen Admin- und Kiosk-Menü. Beide Kiosk-Modi verwenden dieselben globalen Rechtsseiten.

Die zwei globalen Seiten werden in der Datenbank als Klartext gepflegt. Ausschließlich globale Admins dürfen den Inhalt bearbeiten; der Editor bietet Vorschau, Änderungszeitpunkt und einen Hinweis, wenn Inhalte fehlen. Es werden keine realen Betreiberangaben oder Rechtstexte in Repository, Fixtures, Changelog, Logs oder Screenshots aufgenommen.

Der Editor bietet außerdem ausdrücklich einzufügende, beispielhafte Impressums- und Datenschutzhinweise mit klar markierten Platzhaltern. Sie werden beim Setup nicht gespeichert oder veröffentlicht. Die Datenschutzvorlage benennt anwendungsseitige Funktionsbereiche, lässt aber konkrete Rechtsgrundlagen, Anbieter, Fristen und Betreiberangaben für die Prüfung und Ergänzung durch den globalen Admin offen.

Der Seitenaufruf ist nur mit gültigem bestehenden Lager-PIN-Zugriff oder als tatsächlicher globaler Admin möglich. Er nutzt die vorhandene Kiosk-Cookie-Signatur, Generation, Ablauf- und Widerrufsprüfung sowie bestehende PIN-Challenge- und Recovery-Logik. Ein beliebig angemeldetes Konto und öffentliche Allowlist-Ausnahmen reichen nicht. Die Inhalte werden als escaped Klartext ausgegeben; Antworten sind privat und nicht öffentlich cachebar.

## Umsetzung und Abnahme

- [x] Bestehende globale Admin-Berechtigung, Kiosk-Zugriffsprüfung und PIN-Challenge-/Recovery-Routen wiederverwenden; keine parallele Authentifizierung einführen.
- [x] Zwei globale Datenbankinhalte für Impressum und Datenschutz mit sicherem Leerzustand und Änderungszeitpunkt ergänzen.
- [x] Admin-only Editor mit Eingabe als Klartext, Vorschau, Zeitstempel und Fehlend-Inhalt-Hinweis umsetzen.
- [x] Gemeinsame Rechtsseiten für Admin, privaten Kiosk und zentralen Kiosk bereitstellen; Zugriff nur für gültigen Camp-PIN-Zugriff oder tatsächliche globale Admins.
- [x] Ausgabe sicher escapen, Zeilenumbrüche lesbar darstellen und private Cache-Header setzen; Inhalte niemals in Logs oder Beispieldaten übernehmen.
- [x] Links und Footer-Text in Desktop-Footer sowie mobilen Admin- und Kiosk-Menüs ergänzen.
- [x] Tests für Admin-Berechtigung, gültigen/abgelaufenen/widerrufenen PIN-Zugriff, beliebig angemeldete Nicht-Admins, beide Kiosk-Modi, fehlende Inhalte, Escaping und private Cache-Header ergänzen.
- [x] E2E-Tests für Editor/Vorschau und Links auf Desktop und Mobilgeräten ergänzen.
- [x] Abnahme: PIN-Widerruf und -Ablauf entziehen den Zugriff; Nicht-Admins können weder Inhalte bearbeiten noch Rechtsseiten ohne gültigen Kiosk-Zugriff lesen.

## Nicht-Ziele

Keine Veröffentlichung oder Erstellung konkreter rechtlicher Inhalte und keine Speicherung realer Betreiberangaben im Quellcode.

## Abschluss

- [x] Changelog und relevante Dokumentation ergänzen.
- [x] Ruff, Django-Checks, Migrationsabgleich, mypy und vollständige Python-Prüfung ohne lokales Docker abschließen; Browser-Gesamtlauf ausführen und dessen Fehler durch gezielte Abnahme der Korrekturen schließen.
- [x] Unabhängiges Review abgeschlossen; zur Veröffentlichung als Ready for review abgenommen. Kein automatischer Merge.

Das Issue wird durch den Merge geschlossen.

Prüfnachweise: 2310 Python-Tests bestanden, 19 übersprungen. Browser-Gesamtlauf: 381 bestanden, 1 übersprungen, 5 zunächst fehlgeschlagen. Nach Korrekturen wurden die betroffenen Bereiche in Chromium, Firefox und WebKit gezielt geprüft: 42 bestanden. Abschließend außerdem 34 Python-Tests für Rechtsseiten und PWA erfolgreich. Kein erneuter vollständiger Browserlauf nach den Korrekturen.
