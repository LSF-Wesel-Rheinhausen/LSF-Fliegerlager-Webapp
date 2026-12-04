# PR 668: vollständige Rechtstext-Beispiele

- Ersetzt die allgemeinen Gliederungen durch ausgearbeitete Beispiele für Impressum und Datenschutzerklärung der Fliegerlager-App.
- Die Datenschutzhinweise beschreiben Konten, Lager- und Teilnehmerdaten, Abrechnung und Belege, E-Mail, optionale Push-Mitteilungen, Browser-Speicher und PWA-Betrieb sowie Rechte und Löschung.
- Nur Anbietername, Anschrift, E-Mail und optionale Telefonnummer beziehungsweise verantwortliche Person bleiben als konkrete Angaben offen. Installationsabhängige Dienstleister und Betriebsfristen werden als solche kenntlich gemacht; keine Anbieteridentität oder pauschale Aufbewahrungsfrist wird erfunden.
- Die Beispiele bleiben optional: sie werden erst durch die jeweilige Schaltfläche in das Editorfeld kopiert und erst durch Speichern veröffentlicht. Bestehende Texte werden weiterhin vor dem Ersetzen bestätigt.

- Geprüft: 11 fokussierte Python-Tests und 6 Browsertests in Chromium, Firefox und WebKit erfolgreich; Ruff, Formatierung, Django, Migrationsabgleich und mypy grün. Unabhängige Review-Befunde eingearbeitet. Vollständige Abnahme dieses Durchgangs durch CI/CD.
- Der bestehende Entwurf bleibt unverändert. Das separate Stitch-Redesign folgt nach Abschluss der offenen PRs.
