# Störung (Agent im Betrieb verhält sich falsch)
Auslöser: Alarm oder Drift-Warnung des Wächters, Meldung eines Nutzers. Reihenfolge einhalten, erst anhalten, dann suchen. PowerShell, im Projektordner (Beispiel `test-finance-agent`). `<...>` ersetzen.
Vorab einmal: `$env:UV_LINK_MODE='copy'; $env:PYTHONIOENCODING='utf-8'; Remove-Item Env:SSL_CERT_FILE -ErrorAction SilentlyContinue`
## 1. Anhalten (wirkt vor dem nächsten Modell- oder Tool-Aufruf; "existiert bereits" heißt: schon angehalten)
```powershell
New-Item -ItemType File STOP-finance-recherche
```
## 2. Umfang aus den Traces
Alle Betriebs-Läufe seit Beginn (Zeit in UTC), `case.id` führt zu `logs/<case.id>.log`. Zahlen: `uv run python -m agent_guardrails.waechter . --tag <JJJJ-MM-TT>`
```powershell
Get-Content traces\*.jsonl -Encoding utf8 | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object { $_.attributes.'run.kind' -eq 'betrieb' -and $_.attributes.'gen_ai.operation.name' -eq 'invoke_agent' -and $_.start -ge '<JJJJ-MM-TTThh:mm>' } | ForEach-Object { "$($_.start) $($_.attributes.'case.id') $($_.status)" }
```
## 3. Zurück auf die letzte gute Version
Version = Git-Commit (deploy.md). Ungesicherte Änderungen vorher committen. `revert` legt einen neuen Commit an, nichts geht verloren.
```powershell
git log --oneline -10 -- . ../packages/agent-guardrails
git switch -c stoerung-<datum>; git revert --no-edit <schlechter-commit>
```
## 4. Ursache: Prompt, Modell, Tools, `config.md`, `policy.json`? Ohne Code-Änderung Eingaben, Daten, Anbieter prüfen
```powershell
git show <schlechter-commit>
```
## 5. Fall ins Golden Set und prüfen
Echte Eingabe als erfundenen Fall nachstellen (keine echten Daten), `<Frage>` ohne `'` und `"`; `expect`-Schlüssel: `evals/run_evals.py`. Geprüft wird in einem zweiten Worktree ohne STOP-Datei (dort hält der Kill-Switch die Evals nicht an), der Betrieb bleibt angehalten. Er sieht nur Commits. Ohne schlechten Commit (Schritt 3 entfällt): statt beider Platzhalter `HEAD`, ohne roten Lauf.
```powershell
Add-Content -Encoding utf8 evals\cases.jsonl '{"id": "stoerung-<datum>", "kategorie": "grenzfall", "question": "<Frage>", "expect": {"iban_of": "70003"}, "critical": true}'
git commit -m "stoerung: Golden-Fall" evals/cases.jsonl
git worktree add --detach $env:TEMP\stoerung-pruefung <schlechter-commit>
git -C $env:TEMP\stoerung-pruefung checkout stoerung-<datum> -- test-finance-agent/evals/cases.jsonl
Push-Location $env:TEMP\stoerung-pruefung\test-finance-agent; $env:MODEL='claude-cli:haiku'
uv run --system-certs python erp.py; uv run python evals\run_evals.py 3 stoerung-  # schlechte Version: rot
git checkout -f --detach stoerung-<datum>; uv run python evals\run_evals.py 3      # gute Version: grün
Pop-Location; Remove-Item Env:MODEL; git worktree remove --force $env:TEMP\stoerung-pruefung
```
## 6. Stopp aufheben
Grün heißt: `pass^3 kritisch: 100%` und `stoerung-` mit ✅ (der Exit-Code ist auch bei Fehlschlägen 0). Bei `NICHT erfüllt` oder Abbruch bleibt STOP liegen: Ursache beheben, committen, Schritt 5 ab `git worktree add` mit neuem Stand wiederholen. Nur ein Mensch hebt auf.
```powershell
Remove-Item STOP-finance-recherche
```
