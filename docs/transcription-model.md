# Das Transkriptions- und OCR-Modell

**Frage:** Lohnt sich ein Wechsel der Text-Erkennung — Surya oder PaddleOCR PP-StructureV3 statt der aktuellen Engine
(RapidOCR, ONNX)?

**Antwort:** Nein. Beide Kandidaten wurden gemessen, nicht vermutet — und beide verlieren gegen RapidOCR, sobald man die
drei Dinge zählt, auf die es ankommt: Geschwindigkeit, Größe und die Erkennung von Überschriften, Absätzen, Tabellen und
Bildern. Der Struktur Teil der Aufgabe wurde trotzdem gelöst — aber ohne das Modell zu wechseln: aus den Kästchen der
Erkennung wird die Struktur rekonstruiert (`mindunload/services/ocr_layout.py`), mit Tests und einem Benchmark, der
mitläuft.

Die Messungen, die Umgebungen und die Reproduktion stehen unten.

---

## 1. Die Messung

Zwei Seiten, die mit demselben Skript erzeugt werden (`scripts/benchmark_ocr.py`):

* **Der Bericht** — Titel, Überschrift, Absatz, Tabelle mit Kopfzeile, ein Diagramm mit Bildunterschrift, danach noch
  eine Überschrift und ein Absatz. Das ist die Form eines PDF, eines Protokolls oder eines Whiteboards.
* **Das Fenster** — ein Programmfenster im dunklen Design der App selbst (Tabelle mit Kopfzeile, ein Abschnitt mit
  Fließtext). Das ist die Form, die beim Bildschirmfoto während eines Meetings wirklich vorkommt — die App ist dunkel,
  also ist der Text hell auf dunklem Grund.

Gemessen wurde auf demselben Rechner (CPU, ohne GPU-Beschleunigung), mit derselben Bilddatei, mit der Zeit vom Laden des
Modells bis zum fertigen Ergebnis.

|               | RapidOCR (aktuell)                                                                      | Surya 0.14                                    | PaddleOCR PP-StructureV3                                                                                               |
|---------------|-----------------------------------------------------------------------------------------|-----------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Text, Bericht | richtig, aber Bildunterschrift ohne Leerzeichen (`Abbildung1:Verlauf derKostenjeMonat`) | richtig, inklusive Leerzeichen und Umlauten   | richtig                                                                                                                |
| Text, Fenster | richtig, inklusive Umlauten                                                             | richtig, inklusive Umlauten                   | **falsch**: `Oer Grundrissfolgt demBauvortrag`, Wörter zusammengeklebt, Spalten in der Tabelle in falscher Reihenfolge |
| Überschriften | keine (nur Kästchen)                                                                    | ja (Layout-Modell: `SectionHeader`)           | ja (`paragraph_title`)                                                                                                 |
| Absätze       | nein (Fließtext)                                                                        | nein                                          | ja (`text`, Absätze zusammengeführt)                                                                                   |
| Tabellen      | nein                                                                                    | Layout erkennt die Tabelle, Text bleibt flach | **ja**, als HTML-Tabelle mit Kopfzeile                                                                                 |
| Bilder        | nein                                                                                    | Layout erkennt `Picture`/`Figure`             | **ja**, `chart`                                                                                                        |
| Zeit, Bericht | **2,1 s**                                                                               | 7,2 s (warm 1,8 s)                            | 29,2 s                                                                                                                 |
| Zeit, Fenster | **1,1 s**                                                                               | 1,8 s                                         | 20,0 s                                                                                                                 |
| Modelle       | 14 MB (mitgeliefert) + 7,6 MB (Latein)                                                  | 1,9 GB                                        | 1,8 GB                                                                                                                 |
| Pakete        | ONNX Runtime                                                                            | Torch + Transformers                          | PaddlePaddle + PaddleX                                                                                                 |

Gemessen wurde mit:

```bash
# RapidOCR (die Engine der App)
.venv/bin/python scripts/benchmark_ocr.py

# Surya (klassische Linie: Erkennung + Erkennung)
uv venv --python 3.12 /tmp/ocrbench/venv_surya
uv pip install --python /tmp/ocrbench/venv_surya/bin/python surya-ocr==0.14.3
/tmp/ocrbench/venv_surya/bin/python /tmp/ocrbench/run_surya.py

# PaddleOCR PP-StructureV3
uv venv --python 3.12 /tmp/ocrbench/venv_paddle
uv pip install --python /tmp/ocrbench/venv_paddle/bin/python paddleocr paddlepaddle "paddlex[ocr]==3.7.2"
/tmp/ocrbench/venv_paddle/bin/python /tmp/ocrbench/run_paddle.py
```

## 2. Warum nicht gewechselt wird

**PaddleOCR PP-StructureV3 ist der beste bei Dokumenten — und der teuerste.**
Die Struktur ist echt: die Tabelle kommt als HTML mit Kopfzeile zurück, das Diagramm wird als `chart` erkannt, Absätze
werden zusammengeführt. Aber eine Seite braucht 20–30 Sekunden. Die App macht während eines Meetings alle paar Sekunden
ein Bildschirmfoto; ein Foto, das eine halbe Minute braucht, passt nicht in diesen Ablauf. Dazu kommen 1,8 GB Modelle
und 1,4 GB Pakete.

**PaddlePaddle gibt es für die Python-Version der App nicht.** Die App läuft auf Python 3.14 (`pyproject.toml`:
`requires-python = ">=3.12"`, installiert ist 3.14.4). Für 3.14 existiert kein `paddlepaddle`-Rad; die Installation
schlägt mit `No matching distribution found for paddlepaddle` fehl. Ein Wechsel hieße also, die Python-Version der App
zu senken — das ist keine Änderung an einem OCR-Modell, das ist eine Änderung an der ganzen App.

**Surya in der aktuellen Linie (0.23) ist ein Sprachmodell.** Seit 0.23 liest Surya die Seite mit einem
Vision-Language-Model in einem Aufruf — er braucht dafür vLLM (NVIDIA) oder llama.cpp und ein mehr Gigabyte großes
Modell. Auf diesem Rechner stehen 4 GB VRAM zur Verfügung, und die teilt sie sich mit den Ollama-Modellen der App. Die
klassische Linie (0.14) kommt ohne Sprachmodell aus, ist aber mit ~1,9 GB Modellen und Torch genauso schwer — und sie
braucht dasselbe Python ≤ 3.12 (Pillow baut auf 3.14 nicht).

**Und auf dem, was die App tatsächlich braucht, verliert Surya nur.** Auf dem dunklen Fenster ist RapidOCR in Text *und*
Umlauten gleichauf mit Surya; auf dem Bericht verliert RapidOCR nur die Leerzeichen der Bildunterschrift. Was
PP-StructureV3 besser kann — die Tabelle als Tabelle — ist genau das, was sich aus den Kästchen rekonstruieren lässt.

## 3. Was stattdessen geändert wurde

Der Struktur Teil der Aufgabe wird im Code gelöst, nicht durch ein größeres Modell: `mindunload/services/ocr_layout.py`
baut aus den Kästchen der Erkennung, was ein Leser sieht.

* **Überschriften** — gemessen an der *Breite der Buchstaben*, nicht an der Höhe des Kastens. Die Höhe lügt: eine Zeile
  mit Unterlängen (`g`, `p`, `y`)
  ist höher als eine ohne, und die Erkennung legt um jede Zeile ein unterschiedliches Pad. Die Breite eines Zeichens
  wächst nur mit der Schriftgröße. Auf der Testseite löst das den Titel und die beiden Überschriften zuverlässig heraus,
  während die Höhe es nicht tat.
* **Absätze** — Zeilen, die dicht aufeinander folgen, gehören zu einem Absatz. Eine Überschrift schließt den Absatz ab
  und beginnt einen neuen.
* **Tabellen** — zwei oder mehr Zeilen nebeneinander, über mehrere Zeilen wiederholt, sind eine Tabelle; sie wird als
  Markdown-Tabelle mit Kopfzeile geschrieben.
* **Bilder** — eine große Lücke zwischen zwei Blöcken war ein Bild; die Stelle wird als `[Bild]` markiert, damit im
  Protokoll sichtbar bleibt, dass dort etwas stand, das nicht Text ist.

Die Erkennung liefert dabei dieselben Kästchen wie bisher; nur die Ausgabe ist eine mit Struktur. `screens.ocr()` gibt
sie jetzt als Markdown zurück — das ist der Text, der im Meeting-Protokoll landet.

Getestet in `tests/test_ocr_layout.py` (Überschrift, Absatz, Tabelle, Bild, Bildunterschrift, Tabelle mit Leerraum
danach), und der Benchmark
`scripts/benchmark_ocr.py` zeigt die Ausgabe der beiden Testseiten.

## 4. Was offen bleibt

* **Ein Schritt, der noch fehlt:** die Kästchen der Erkennung sind bei Screenshots mehrspaltiger Fenster (mehrere
  Monitore nebeneinander) nicht einem Bildschirm zuzuordnen. Die App fotografiert alle Monitore als *ein*
  Bild; die Spalten müssten vor der Erkennung getrennt werden, sonst liest der Recognizer Zeilen quer über beide
  Bildschirme. Das ist unabhängig vom Modell und wäre der nächste Schritt.
* **Surya 0.23 bleibt eine Option**, wenn die App sich je entscheidet, ein eigenes Vision-Language-Model zu betreiben —
  dann wäre die Frage nicht mehr „OCR-Engine“, sondern „welches VLM“; die Antwort dort ist eine andere Frage mit einer
  anderen Antwort.
