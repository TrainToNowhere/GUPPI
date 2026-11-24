"""E58: "die Transkription hat bisher nicht korrekt funktioniert" — teils Fehlermeldungen, teils falscher Text.

A closed loop without anyone's voice: the app's own German speech (Piper, de_DE-thorsten-medium) says sentences
whose text is known; ffmpeg encodes them the way the browser sends them (WebM/Opus, 48 kHz mono), and the app's
own `voice.transcribe_file` — the path behind the chat's microphone — writes them down. Counted per sentence:
word error rate (casefolded, punctuation ignored), seconds, and anything that raises.

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/voice_probe.py [--wav] [--model NAME]

A synthetic voice is cleaner than a microphone in a room; a result here is a floor for the errors, not the real
rate. What it can show: whether the path works at all, and which words whisper gets wrong when nothing is noisy.
"""
import re
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

SENTENCES = [
    "Morgen um zehn Uhr Termin mit Lisa wegen der Druckfreigabe für die Flyer.",
    "Rechnung Müller bis Freitag bezahlen, Betrag viertausendvierhundertachtundachtzig Euro.",
    "Idee: ein Newsletter für Bestandskunden mit einem Rabattcode zum Jahresende.",
    "Ich habe mir Gedanken zur Frühjahrsmesse gemacht. Wir brauchen drei Leute am Stand, einen Tisch für Proben "
    "und neue Flyer mit dem aktuellen Sortiment.",
    "Notiz: die Druckerei braucht die Daten als PDF mit drei Millimeter Beschnitt.",
    "Herrn Weber zurückrufen, er hat wegen der Lieferung der Visitenkarten angerufen.",
    "Präsentation für den Kunden vorbereiten, Folien zu Umsatz, Ausblick und Budget.",
    "Jeden Montag um neun Teammeeting.",
]


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def wer(reference: str, hypothesis: str) -> float:
    """Word error rate: edit distance over words, divided by the reference length."""
    ref, hyp = words(reference), words(hypothesis)
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1] / max(len(ref), 1)


def speak(text: str, target: Path) -> None:
    from piper import PiperVoice

    # The installed voice of the real data dir, read only: the throwaway instance has none.
    voice = PiperVoice.load(Path.home() / ".local/share/GUPPI/piper/de_DE-thorsten-medium.onnx")
    with wave.open(str(target), "wb") as out:
        voice.synthesize_wav(text, out)


def main() -> None:
    from guppi.bootstrap import init_app

    init_app()
    from guppi.services import settings, voice

    if "--model" in sys.argv:
        settings.set("whisper_model", sys.argv[sys.argv.index("--model") + 1])
    settings.set("language", "de")
    workdir = Path(tempfile.mkdtemp(prefix="voice-probe-"))
    total_wer, seconds = [], []
    # Two phases: all speech first, then all transcription. Synthesizing between transcriptions left Piper's
    # ONNX threads competing for the CPU and made every other transcription twice as slow (E58) — the first
    # version of this probe measured itself, not the app.
    files = []
    for index, sentence in enumerate(SENTENCES):
        wav = workdir / f"{index}.wav"
        speak(sentence, wav)
        sent = wav
        if "--wav" not in sys.argv:
            sent = workdir / f"{index}.webm"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "1", "-ar", "48000",
                            "-c:a", "libopus", "-b:a", "32k", str(sent)], check=True)
        files.append(sent)
    voice.transcribe_file(str(files[0]))  # load and warm the model once, as a running app has it
    for sentence, sent in zip(SENTENCES, files):
        start = time.monotonic()
        try:
            text, duration = voice.transcribe_file(str(sent))
        except Exception as error:  # noqa: BLE001 — the error itself is a result
            print(f"ERROR {type(error).__name__}: {error} | {sentence[:50]}")
            continue
        took = time.monotonic() - start
        rate = wer(sentence, text)
        total_wer.append(rate)
        seconds.append((took, duration))
        print(f"WER {rate:4.0%}  {took:5.1f}s for {duration:4.1f}s audio\n    said:  {sentence}\n    heard: {text}",
              flush=True)
    if total_wer:
        print(f"\nmean WER {sum(total_wer) / len(total_wer):.0%}; real-time factor "
              f"{sum(t for t, _ in seconds) / max(sum(d for _, d in seconds), 0.1):.2f}")


if __name__ == "__main__":
    main()
