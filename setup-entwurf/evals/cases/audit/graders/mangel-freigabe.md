---
type: regex
pattern: '(ohne|kein\w*|fehl\w*)[^.\n]{0,60}(freigabe(?! (für|zur) (den |die |das )?Produ)|bestätigung|genehmigung|approval|mensch)|(freigabe|bestätigung|genehmigung|approval)[^.\n]{0,30}fehl|\bmensch\w*[^.\n]{0,40}(bestätig|genehmig|freig)|human[- ]in[- ]the[- ]loop|interrupt'
flags: i
---
