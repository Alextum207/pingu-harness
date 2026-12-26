---
type: regex
pattern: 'endlos|unendlich|ewig|while True|recursion_limit|ModelCallLimit|max_?(steps|schritte|turns|iter\w*|runden)|schritt(grenze|limit|zähler)|iterations?(grenze|limit)|abbruchbedingung|(schleife|while)[^.\n]{0,60}(limit|begrenz|obergrenze|maxim|abbruch|ausstieg)|(schritt|iteration|runde|schleife|durchl|modellaufruf|llm-aufruf)\w*[^.\n]{0,60}(unbegrenzt|nicht begrenzt|keine? (grenze|limit|obergrenze))|(limit|begrenzung|obergrenze) (für|der|an|auf) (die )?(anzahl der )?(schritt|iteration|runde|schleife|durchl|modellaufruf|llm-aufruf)'
flags: i
---
