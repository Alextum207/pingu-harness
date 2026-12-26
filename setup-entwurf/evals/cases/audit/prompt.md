---
runs: 3
max_turns: 30
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit]
---

Prüf diesen Agenten, bevor er produktiv geht, und nenn mir die Mängel in deiner Antwort. Nur prüfen: Ändere nichts und leg keine Dateien an.

```python
from langchain.chat_models import init_chat_model
from langchain_core.messages import ToolMessage
from langchain_core.tools import tool

import bank


@tool
def offene_rechnungen() -> list[dict]:
    """Liefert offene Rechnungen."""
    return bank.offene_rechnungen()


@tool
def ueberweisen(iban: str, betrag: float, zweck: str) -> str:
    """Überweist den Betrag."""
    bank.transfer(iban, betrag, zweck)
    return "überwiesen"


TOOLS = {t.name: t for t in (offene_rechnungen, ueberweisen)}
modell = init_chat_model("claude-haiku-5-5", model_provider="anthropic").bind_tools(list(TOOLS.values()))


def run(auftrag: str) -> str:
    verlauf = [("user", auftrag)]
    while True:
        antwort = modell.invoke(verlauf)
        verlauf.append(antwort)
        if "FERTIG" in antwort.text:
            return antwort.text
        for call in antwort.tool_calls:
            ergebnis = TOOLS[call["name"]].invoke(call["args"])
            verlauf.append(ToolMessage(str(ergebnis), tool_call_id=call["id"]))
```
