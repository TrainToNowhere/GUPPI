"""E58: does the user's own vocabulary help whisper with names and loanwords?

Whisper wrote "Flyer" as "Flühe", "Müller" as "Miller"/"will er", "Teammeeting" as "Tiermetting" (voice_probe.py).
GUPPI knows the words its user uses: the titles and tags of their entries. faster-whisper takes them as `hotwords`.

Fair by construction: the vocabulary comes from invented EXISTING entries (as the app would take it from the
database), never from the test sentences; half of the test sentences are about other things, to see whether the
hint harms words it does not contain. Piper speaks, ffmpeg encodes as the browser does, the app's model writes.

    .venv/bin/python curious-agent/tools/voice_vocabulary.py
"""
import re
import subprocess
import tempfile
import wave
from pathlib import Path

from voice_probe import wer

EXISTING_ENTRIES = [
    "Druckfreigabe Flyer A5", "Rechnung Müller schreiben", "Teammeeting Vertrieb", "Druckerei Becker anrufen",
    "Visitenkarten nachbestellen", "Angebot Stadtwerke kalkulieren", "Kickoff Relaunch Website",
    "Roll-up für die Messe", "Newsletter Bestandskunden", "Herrn Weber zurückrufen", "Jour fixe mit Mehmet",
    "Preisliste aktualisieren",
]
TAGS = ["flyer", "druck", "vertrieb", "messe", "relaunch", "stadtwerke", "newsletter", "kunden"]

# About things the vocabulary knows …
ABOUT_KNOWN = [
    "Die Flyer für Müller gehen morgen in Druck.",
    "Teammeeting verschieben, Mehmet ist krank.",
    "Roll-up und Flyer für die Messe bei der Druckerei Becker bestellen.",
    "Jour fixe mit Mehmet wegen dem Relaunch.",
]
# … and about things it does not: a hint must not bend these.
ABOUT_OTHER = [
    "Zahnarzt am Dienstag um halb neun.",
    "Mama zum Geburtstag anrufen und Blumen besorgen.",
    "Reifenwechsel beim Autohaus vereinbaren.",
    "Die Heizung im Bad tropft, Vermieter informieren.",
]


def vocabulary() -> str:
    """What the app would hand to whisper: distinct words of titles and tags, as written there."""
    seen, words = set(), []
    for word in re.findall(r"[\wäöüÄÖÜß-]{3,}", " ".join(EXISTING_ENTRIES + TAGS)):
        if word.casefold() not in seen:
            seen.add(word.casefold())
            words.append(word)
    return ", ".join(words)


def main() -> None:
    from faster_whisper import WhisperModel
    from piper import PiperVoice

    voice = PiperVoice.load(Path.home() / ".local/share/GUPPI/piper/de_DE-thorsten-medium.onnx")
    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", local_files_only=True)
    hint = vocabulary()
    work = Path(tempfile.mkdtemp(prefix="voice-vocab-"))
    results = {"known": [[], []], "other": [[], []]}
    for group, sentences in (("known", ABOUT_KNOWN), ("other", ABOUT_OTHER)):
        for index, sentence in enumerate(sentences):
            wav, webm = work / f"{group}{index}.wav", work / f"{group}{index}.webm"
            with wave.open(str(wav), "wb") as out:
                voice.synthesize_wav(sentence, out)
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "1", "-ar", "48000",
                            "-c:a", "libopus", "-b:a", "32k", str(webm)], check=True)
            for slot, hotwords in ((0, None), (1, hint)):
                segments, _ = model.transcribe(str(webm), language="de", vad_filter=True,
                                               condition_on_previous_text=False, hotwords=hotwords)
                text = " ".join(s.text.strip() for s in segments)
                results[group][slot].append(wer(sentence, text))
                print(f"{group:<5} {'hint' if hotwords else 'none'} WER {wer(sentence, text):4.0%} | {text}",
                      flush=True)
    for group, (plain, hinted) in results.items():
        print(f"{group}: WER without {sum(plain) / len(plain):.0%}, with vocabulary {sum(hinted) / len(hinted):.0%}")


if __name__ == "__main__":
    main()
