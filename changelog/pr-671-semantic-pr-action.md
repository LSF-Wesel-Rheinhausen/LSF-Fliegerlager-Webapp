# PR #671: semantic PR title action aktualisieren

- Aktualisiert `amannn/action-semantic-pull-request` auf v6.1.4 und behält die vollständige Commit-SHA-Pin bei.
- Passt die Workflow-Regression an den verifizierten Release-Commit an. Die Prüfung verlangt weiterhin genau die gepinnte Action und verbietet Checkout- und Run-Schritte im `pull_request_target`-Job.
- Prüfung: 22 fokussierte Workflow-Pin-Tests sowie Ruff/Formatprüfung bestanden; unabhängiges Review ohne Befund.
