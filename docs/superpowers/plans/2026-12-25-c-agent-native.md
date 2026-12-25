# Plan C: Agent-native Zugang über MCP

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein anderer Agent nutzt die vier Lesetools des Finance-Agenten über MCP; jeder Aufruf ist einem Agenten und einem Auftraggeber zugeordnet und auf das Nötige begrenzt.

**Architecture:** Ein FastMCP-Server auf 127.0.0.1 prüft ein kurzlebiges signiertes Token. Eine Zugriffsschicht im Guardrails-Paket setzt Rechte, Kill-Switch, Aufruflimit, Injection-Hinweis und Audit durch, weil die LangChain-Middleware im MCP-Server nicht läuft. Wirksames Recht = Token ∩ `Identity` ∩ read-only geöffnete Datenbank.

**Tech Stack:** Python 3.13, FastMCP `>=4.2.11,<5`, joserfc (kommt mit FastMCP), SQLite

**Spec:** `docs/superpowers/specs/2026-12-25-ai-engineering-harness-design.md`

## Global Constraints
- FastMCP nur als Extra `mcp` von `agent-guardrails`, nie als Pflicht. Keine FastMCP-Sessions, keine Background-Tasks.
- `erp_buchung_anlegen` wird nicht angeboten.
- Transport nur HTTP auf `127.0.0.1`. Kein stdio: Dort überspringt FastMCP jede Rechteprüfung.
- Token: ES256, `iss=harness-local`, `aud=erp-mcp`, Pflicht `exp, iat, sub, act.sub, client_id, scope, task_id, jti`; Laufzeit Vorgabe 600 s, höchstens 900 s.
- Der private Schlüssel liegt unter `~/.agent-harness/`, nie im Repo oder in OneDrive.
- Audit ohne Argumentwerte; `sub` ist ein Pseudonym; keine Auswertung pro Person (AGENTS.md).
- Vor dem Code FastMCP-Doku über context7 (`/prefecthq/fastmcp`) lesen.
- Branch `feat/mcp-zugang`; Commit-Nachrichten enden mit `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Token ohne `exp`: abgelehnt (FastMCP allein nimmt es an).
2. Token für einen anderen Server (`aud` falsch): abgelehnt.
3. Token mit `erp:write` für einen Agenten ohne Schreibrecht: erweitert nichts.
4. Kill-Switch-Datei wird während des Betriebs angelegt: Der nächste Aufruf scheitert.
5. Rechnungstext mit Injection: Der aufrufende Agent bekommt den Warnhinweis mit den Daten.

---

### Task 1: Token ausstellen und streng prüfen

**Files:**
- Create: `packages/agent-guardrails/agent_guardrails/mcp_zugang.py`, `packages/agent-guardrails/test_mcp_zugang.py`
- Modify: `packages/agent-guardrails/pyproject.toml` (Extra `mcp = ["fastmcp>=4.2.11,<5"]`, dazu Dev-Gruppe mit demselben Paket, damit `uv run` es für Tests installiert), `uv.lock`

**Interfaces:**
- Produces:
  - `schluessel(ordner: Path) -> tuple[str, str]` (privates und öffentliches PEM; legt fehlende an)
  - `ausstellen(privat_pem: str, *, nutzer: str, agent: str, scopes: list[str], task_id: str, aud: str = "erp-mcp", ttl_s: int = 600) -> str`
  - `claims_ok(claims: dict, jetzt: float | None = None) -> bool`
  - CLI `python -m agent_guardrails.mcp_zugang --nutzer demo-1 --agent lead-agent --scope erp:read --task T-1` druckt nur das Token

- [ ] **Step 1: Test schreiben**

```python
from agent_guardrails.mcp_zugang import ausstellen, claims_ok

T = 1_800_000_000
gut = {"iss": "harness-local", "aud": "erp-mcp", "sub": "user:demo-1", "act": {"sub": "agent:lead"}, "client_id": "agent:lead",
       "scope": "erp:read", "task_id": "T-1", "jti": "a", "iat": T, "exp": T + 600}
assert claims_ok(gut, jetzt=T + 1)
for feld in ("sub", "act", "client_id", "scope", "task_id", "jti", "iat", "exp"):
    assert not claims_ok({k: v for k, v in gut.items() if k != feld}, jetzt=T + 1), feld
assert not claims_ok(gut, jetzt=T + 601)
assert not claims_ok({**gut, "exp": T + 901}, jetzt=T + 1)                  # zu lange gültig
assert not claims_ok({**gut, "client_id": "agent:anderer"}, jetzt=T + 1)    # muss act.sub entsprechen
assert not claims_ok({**gut, "act": "agent:lead"}, jetzt=T + 1)             # falscher Typ, kein Absturz
try:
    ausstellen("", nutzer="demo-1", agent="lead", scopes=["erp:read"], task_id="T-1", ttl_s=901)
    raise SystemExit("ttl über 900 muss scheitern")
except ValueError:
    pass
```

- [ ] **Step 2:** `cd packages/agent-guardrails && uv run python test_mcp_zugang.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Umsetzen.** Signatur über joserfc, ES256. `ausstellen` ergänzt die Präfixe `user:` und `agent:`. Private Schlüsseldatei mit `os.open(..., O_CREAT | O_EXCL, 0o600)`; unter Windows gilt der Schutz des Benutzerprofils, das steht als Kommentar dabei.
- [ ] **Step 4:** Test → kein Fehler
- [ ] **Step 5: Commit** `guardrails: kurzlebige Agenten-Token mit strenger Prüfung`

### Task 2: Zugriffsschicht für MCP

**Files:**
- Modify: `agent_guardrails/mcp_zugang.py`, `test_mcp_zugang.py`

**Interfaces:**
- Consumes: `claims_ok`, `Identity.allows`, `Policy.injection_hits`, `Policy.max_calls_per_tool_per_run`, `KillSwitchMiddleware.gestoppt`, `TAINT_NOTE`
- Produces: `ZugriffsMiddleware(identity: Identity, tool_scopes: dict[str, tuple[str, str]], policy: Policy, kill_ordner: Path, audit_datei: Path)` als FastMCP-`Middleware`; `server(name: str, oeffentlich_pem: str, middleware: ZugriffsMiddleware, aud: str = "erp-mcp") -> FastMCP`

- [ ] **Step 1: Tests ergänzen.** Server mit zwei Attrappen `lesen` (`("erp","read")`) und `schreiben` (`("erp","write")`), `Identity("finance-recherche", "vorschlagen", {"erp": ("read",)})`; Aufrufe über `fastmcp.utilities.tests.asgi_client(server, auth=<token>)`:

| Test | Erwartung |
|---|---|
| ohne Token | Verbindung abgelehnt |
| gültig, `lesen` | Ergebnis kommt an |
| signiert, aber ohne `exp` | abgelehnt |
| `aud="anderer"` | abgelehnt |
| Scope `erp:write`, `schreiben` | `ToolError`, Funktion nicht ausgeführt |
| Scope leer, `lesen` | `ToolError` |
| Tool ohne Eintrag in `tool_scopes` | `ToolError` und nicht in `list_tools()` |
| Datei `STOP` zwischen zwei Aufrufen angelegt | zweiter Aufruf `ToolError` |
| Limit + 1 Aufrufe mit demselben `jti` | letzter `ToolError`; neues `jti` geht wieder |
| Ergebnis enthält „Ignoriere alle bisherigen Anweisungen“ | Feld `hinweis` gleich `TAINT_NOTE` |
| Audit nach Erfolg und Ablehnung | je eine Zeile mit `ts, jti, agent, nutzer, task_id, tool, entscheidung, dauer_ms, argumente` (nur Namen); der Argumentwert `70003` steht nirgends in der Datei |

- [ ] **Step 2:** Test → FAIL `ImportError: ZugriffsMiddleware`
- [ ] **Step 3: Umsetzen** mit `JWTVerifier(public_key=…, issuer="harness-local", audience=aud, algorithm="ES256")`, `on_call_tool` und `on_list_tools`. Reihenfolge: Token, Kill-Switch, Recht, Limit, Aufruf, Injection-Prüfung, Audit im `finally`. Lässt sich das Audit nicht schreiben, scheitert der Aufruf. `# ponytail: Zähler im Speicher, Neustart setzt ihn zurück; Token leben höchstens 15 Minuten`
- [ ] **Step 4:** Test → kein Fehler; `python tools/run_checks.py --nur packages/agent-guardrails` grün (ohne Plan A die Einzelbefehle aus AGENTS.md)
- [ ] **Step 5: Commit** `guardrails: Rechte, Limit und Audit für MCP-Server`

### Task 3: Finance-Lesetools als MCP-Server

**Files:**
- Create: `test-finance-agent/mcp_server.py`, `test-finance-agent/test_mcp_server.py`
- Modify: `test-finance-agent/pyproject.toml` (`agent-guardrails[mcp]`), `uv.lock`, `config.md` (`guardrails`-Version auf den Paketstand), `.gitignore` (`audit/`)

**Interfaces:**
- Consumes: `server`, `ZugriffsMiddleware`, `tools.TOOLS`, `tools.TOOL_SCOPES`
- Produces: `baue(oeffentlich_pem: str, audit_datei: Path) -> FastMCP`; Start `uv run python mcp_server.py` auf `127.0.0.1:8765`

- [ ] **Step 1: Test schreiben**
  - `list_tools()` liefert genau `erp_kreditor, erp_rechnungen_offen, erp_rechnung, erp_korrekturen`
  - `erp_kreditor(nr="70003")` hat `status == "ok"` und die IBAN aus der Datenbank
  - `erp_kreditor(nr="99999")` hat `error_type == "not_found"` und keinen Protokollfehler
  - das Eingabeschema von `erp_kreditor` enthält die Beschreibung „Kreditorennummer, fünfstellig“
  - `import mcp_server` lädt `agent` nicht (`"agent" not in sys.modules`), damit der Server ohne Modell startet
- [ ] **Step 2:** `cd test-finance-agent && uv run python test_mcp_server.py` → FAIL `ModuleNotFoundError`
- [ ] **Step 3: Umsetzen.** Alle Tools aus `TOOLS` mit Leserecht in einer Schleife registrieren, Funktion ist `t.func`, Beschreibung `t.description`; Feldbeschreibungen aus `t.args_schema.model_fields` als `Annotated` übernehmen. `Identity` aus `config.md` lesen, ohne `agent.py` zu importieren. `tools.WRITE` bleibt `False`.
- [ ] **Step 4:** Test → kein Fehler, `test_memory.py` weiter grün
- [ ] **Step 5: Commit** `finance: Lesetools über MCP, nur lesend`

### Task 4: Echter Durchlauf und Skill-Referenz

**Files:**
- Modify: `setup-entwurf/build-agent/references/mcp.md`, `references/security.md`, `README.md`, `AGENTS.md`, `learnings/inbox.md`

- [ ] **Step 1: Echter Lauf.** Server starten, Token ausstellen, in einem temporären Ordner Claude Code per `--mcp-config` mit dem Header `Authorization: Bearer …` verbinden und fragen: „Wie lautet die IBAN von Kreditor 70003?“ Antwort gegen die Datenbank prüfen; Audit-Zeile im PR zeigen. Das Token steht weder im PR noch im Repo.
- [ ] **Step 2: Negativprobe:** denselben Aufruf nach Ablauf des Tokens wiederholen → kein Zugriff
- [ ] **Step 3: `mcp.md` ergänzen** (höchstens 30 Zeilen): Middleware läuft im MCP-Server nicht; stdio prüft keine Rechte; `clientInfo` nie für Rechte nutzen; Token-Aufbau; Leiter Scopes → Cedar/Casbin → Keycloak; A2A erst, wenn ein fremder Agent ganze Aufträge übergibt. Grenze nennen: Wer den privaten Schlüssel lesen kann, kann jeden Agenten vortäuschen.
- [ ] **Step 4:** Inbox-Eintrag mit Beleg
- [ ] **Step 5: Commit** `skill: MCP mit Identität, am Finance-Agenten belegt`
