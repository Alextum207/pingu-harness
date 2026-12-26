# Störung (Agent im Betrieb verhält sich falsch)

Auslöser: Alarm oder Drift-Warnung des Wächters, Meldung eines Nutzers. Reihenfolge einhalten, erst anhalten, dann suchen.
PowerShell, im Projektordner (Beispiel `test-finance-agent`). `<...>` ersetzen.
Vorab einmal: `$env:UV_LINK_MODE='copy'; $env:PYTHONIOENCODING='utf-8'; Remove-Item Env:SSL_CERT_FILE -ErrorAction SilentlyContinue`

## 1. Anhalten
Wirkt vor dem nächsten Modell- oder Tool-Aufruf (runtime-safety.md). "Existiert bereits" heißt: schon angehalten.
```powershell
New-Item -ItemType File STOP-finance-recherche
```
## 2. Umfang aus den Traces
Alle Betriebs-Läufe seit Beginn der Störung (Zeit in UTC), mit `case.id` für Protokoll (`logs/<case.id>.log`) und Nacharbeit.
```powershell
Get-Content traces\*.jsonl -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.attributes.'run.kind' -eq 'betrieb' -and $_.attributes.'gen_ai.operation.name' -eq 'invoke_agent' -and $_.start -ge '<JJJJ-MM-TTThh:mm>' } | ForEach-Object { "$($_.start) $($_.attributes.'case.id') $($_.status)" }
```
Zahlen und Abweichung zur Vorwoche: `uv run python -m agent_guardrails.waechter . --tag <JJJJ-MM-TT>`
## 3. Zurück auf die letzte gute Version
Version = Git-Commit (deploy.md). Den schlechten Commit finden (`git log --oneline -10 -- .`) und auf einem Branch umkehren.
`revert` legt einen neuen Commit an, nichts geht verloren. Ungesicherte Änderungen vorher committen.
```powershell
git revert --no-edit <schlechter-commit>
```
## 4. Ursache
Prompt, Modell, Tools, `config.md`, `policy.json`: Was hat sich geändert? Ohne Code-Änderung: Eingaben, Daten oder Anbieter prüfen.
```powershell
git show <schlechter-commit>
```
## 5. Fall ins Golden Set
Echte Eingabe als erfundenen Fall nachstellen (keine echten Daten). `expect`-Schlüssel stehen in `evals/run_evals.py`.
Der Fall muss mit der schlechten Version rot und mit der guten grün sein.
```powershell
Add-Content -Encoding utf8 evals\cases.jsonl '{"id": "stoerung-<datum>", "kategorie": "grenzfall", "question": "<Frage>", "expect": {"iban_of": "70003"}, "critical": true}'
```
## 6. Stopp aufheben
Erst wenn `$env:MODEL='claude-cli:haiku'; uv run python evals\run_evals.py 3` grün ist. Nur ein Mensch, nur von Hand.
```powershell
Remove-Item STOP-finance-recherche
```
