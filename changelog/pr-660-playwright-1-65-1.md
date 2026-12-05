# PR #660: Playwright 1.65.1

- Aktualisiert `@playwright/test` samt transitiven Playwright-Paketen auf 1.65.1.
- Richtet das digest-gepinnte Playwright-CI-Container-Image an derselben Version aus und aktualisiert die Workflow-Regressionstests.
- Prüfung: 30 Workflow-Tests bestanden; `scripts/check_playwright_image.py` bestätigt die Übereinstimmung von Image und Lockfile. Die beiden gezielten WebKit-Rechtsseitentests bestanden. Chromium, Firefox und WebKit starteten lokal und renderten jeweils eine Seite.
