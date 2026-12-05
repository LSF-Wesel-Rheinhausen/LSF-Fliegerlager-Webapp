# Plan zu Issue #188: Camp-Einwilligungen und Unterlagen

## Ziel und Abnahme

Admins können pro Camp Regeln, Zusatz-Erklärungen und Vorlagen konfigurieren; Teilnehmende und erforderlichenfalls ihre Erziehungsberechtigten akzeptieren diese oder laden unterschriebene Unterlagen hoch. Ausstehende Nutzer dürfen nur Profil, Dokumente, Regeln und Legal-Seiten öffnen. Die Einschränkung wird serverseitig durchgesetzt, auch bei direkten URL-Aufrufen.

## Modell und Admin-Ablauf

- Neue versionierte Camp-Einwilligungsdefinitionen mit einfachem Formulartyp (Text, Textarea, Datum, Checkbox), Erklärungen und Vorlagen erfassen. Keine ausführbaren Templates. Im Entwurf bearbeiten, explizit veröffentlichen; veröffentlichte Versionen unveränderlich halten und Einreichungen dauerhaft auf ihre Version beziehen.
- Pro Erklärung Eingabemodus `online`, `upload` oder `either` anbieten; Mindestfelder und gewünschte Unterlagen je Camp konfigurierbar machen. Keine globale Rechtsvorlage oder medizinische Detailfragen erfinden.
- Feature Control standardmäßig für bestehende Camps aus. Aktivierung erst nach Admin-Konfiguration und klarer Warnung, dass bestehende Nutzer die neuen Anforderungen erfüllen müssen; Nutzer nicht stillschweigend deaktivieren.

## Einreichung und Zugriffsschutz

- Einwilligung online durch explizit protokollierte Erklärung der handelnden Person; dies nicht als qualifizierte elektronische Signatur darstellen. Bei Minderjährigen zusätzliche Erklärungen erfassen. Erziehungsberechtigte explizit und scoped zuordnen; Buchungs-/Familienbeziehung allein begründet keine Vertretungsberechtigung.
- Alter anhand Geburtsdatum zum Campbeginn bestimmen. Fehlendes Geburtsdatum vor Freigabe erheben. Minderjährige benötigen die konfigurierte Erziehungsberechtigten-Erklärung; unterschriebener Upload ist je Erklärung konfigurierbar.
- Einreichungen versioniert mit Status `submitted`, `approved`, `rejected`, Ablehnungsgrund, Einreicher und Audit-Zeitpunkten speichern. Admin kann prüfen, genehmigen oder mit Begründung ablehnen; Nutzer kann korrigieren und erneut einreichen. Bei neuer publizierter Version ist die erneute Annahme erforderlich; alte Belege bleiben erhalten.
- Nur private Dokumentablage: PDF/JPEG/PNG bis 10 MiB, Inhalt und Dateityp validieren, Dateinamen bereinigen. Download ausschließlich für den Eigentümer, zugeordnete vertretungsberechtigte Person und autorisierte Admins; keine Service-Worker-Caches. Aufbewahrung dokumentieren, keine automatische Löschung bis Camp-Admin eine Richtlinie festlegt.
- Dokumentfreigabe als zusätzliche Berechtigungsvoraussetzung integrieren; vorhandenen fachlichen Teilnehmerstatus nicht automatisch verändern. Solange erforderliche Einreichungen fehlen oder geprüft werden, bleibt die normale App-Nutzung gesperrt; vollständige Admin-Genehmigung hebt nur diese Sperre auf. Bestehende Anmelde-/Aktivierungsprüfungen bleiben zusätzlich bestehen. Alle teilnehmerseitigen Schreib-/Buchungsrouten serverseitig für ausstehende Nutzer sperren, auch private und zentrale Direkt-URLs.

## Prüfung und offene fachliche Annahme

- Tests für Altersberechnung am Campstart, fehlendes Geburtsdatum, Camp-Isolation, Feature-Off/On, Versionierung und erneute Annahme, Ablehnung/Wiedereinreichung, Rollen/Downloads, ungültige und übergroße Uploads sowie direkte URL-Sperren.
- Prüfen, dass bei Minderjährigen die Admin-Prüfung auch die dokumentierte Vertretungsberechtigung umfasst; eine Buchungspartner-Beziehung genügt nicht. Ein unterschriebener Nachweis kann von der betroffenen Person hochgeladen werden; der Erziehungsberechtigte muss dafür nicht selbst Lagerteilnehmer sein.
- Annahme für v1: „minderjährig“ bedeutet unter 18 am Campbeginn (deutsche Volljährigkeitsgrenze). Die anwendbare Vertretungs-/Einwilligungsregel bleibt konfigurierbare Camp-Policy und wird nicht als Rechtsberatung behauptet.
- Keine externe Signaturintegration, keine medizinischen Felder und keine automatische Dokumentlöschung in v1.

## Konkrete v1-Abgrenzung und Planungsdefaults

- Nach der Redesign-Abnahme umsetzen; neue Ansichten im selben Stitch-Projekt entwerfen und referenzieren. Öffentliches API wird nicht eingeführt: Django-Routen, Formulare, Services und additive Migrationen.
- Zwei Zielgruppen je Definition: alle Personen oder unter 18 am Lagerbeginn. Verpflichtende Lagerregeln für alle; zusätzliche Minderjährigen-Erklärungen unabhängig davon. Teilnehmer und erfasste Angehörige berücksichtigen; nicht angemeldete Kinder werden durch nachgewiesene Vertretung bearbeitet.
- Kein neuer externer Eltern-Accountdienst. Online-Vertretung nur durch vorhandene authentifizierte Identität mit explizit dokumentierter, adminbestätigter Zuordnung; alternativ unterschriebener Upload, den der Admin prüft. Eine bloße Namenseingabe gilt nicht als bestätigte Vertretung.
- Gemeinsamer Berechtigungsservice für Seiten und Mutationen; innerhalb relevanter Transaktionen Camp zuerst sperren und Dokumentfreigabe erneut prüfen. Regeln, Unterlagen/Status, notwendige Profil-/PIN-Verwaltung, Hilfe, Abmeldung und Rechtstexte bleiben erreichbar; Essen/Getränke/Spenden/Dienste/Vollmachten und andere Fachmutationen bleiben gesperrt. Lagerbezogene Funktionsschalter gelten zusätzlich. Bestehende Buchungen werden nicht verändert.
- Neue Formularversion erfordert erneute Einreichung und Prüfung nach ausdrücklicher Veröffentlichung; Warnung vor Auswirkungen auf bestehende Freigaben. Keine automatische Migration vorhandener Teilnehmer auf inaktiv.
- Adminliste zeigt fehlend/eingereicht/abgelehnt/freigegeben je Person und Erklärung; Ablehnung mit Grund, neue Einreichung als Revision. Benachrichtigungen nach Commit ohne Dokumentinhalte oder Anhänge; keine sensiblen Inhalte in Logs.
- Aufbewahrung ist ein konfigurierbarer Betriebswert, nicht aus Rechtsfristen geraten: automatisches Löschen standardmäßig aus, explizite berechtigte Löschung und Löschung mit dem Teilnehmer müssen Datei und Metadaten berücksichtigen. Keine unbegrenzte Aufbewahrung als Empfehlung darstellen.
