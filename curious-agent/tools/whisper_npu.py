#!/usr/bin/env python3
"""E73: speech recognition on the NPU — as good, as fast, and how much CPU does it leave free?

The user (2026-11-25): "installiere openvino und miss whisper auf der npu". The app transcribes with faster-whisper
large-v3-turbo on the CPU (int8, services/voice.py) — the CPU colibri needs too. This machine has an Intel Meteor Lake
NPU; OpenVINO GenAI runs the same model (OpenVINO/whisper-large-v3-turbo-int8-ov) there.

E58's closed loop: Piper says sentences whose text is known, ffmpeg turns them into 16 kHz mono, each backend writes
them down. Per backend: load (or compile) time, word error rate, real-time factor, and the CPU seconds the process
spent while transcribing — the number that says whether the NPU frees the CPU.

    .venv/bin/python curious-agent/tools/whisper_npu.py AUDIO_DIR [--backends faster-cpu,ov-cpu,ov-npu]

AUDIO_DIR caches the spoken sentences between runs. Invented sentences only.
"""
import argparse
import resource
import statistics
import subprocess
import sys
import time
import wave
from pathlib import Path

sys.path.insert(0, "curious-agent/tools")

from voice_probe import SENTENCES, speak, wer  # noqa: E402

OV_MODEL = Path.home() / ".local/share/GUPPI/openvino/whisper-large-v3-turbo-int8-ov"


def cpu_seconds() -> float:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return usage.ru_utime + usage.ru_stime


def prepare(audio_dir: Path) -> list[tuple[str, Path, float]]:
    """Each sentence as 16 kHz mono WAV, spoken once and kept."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for number, text in enumerate(SENTENCES):
        raw, wav = audio_dir / f"{number}.raw.wav", audio_dir / f"{number}.wav"
        if not wav.exists():
            speak(text, raw)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-ar", "16000", "-ac", "1", str(wav)],
                           check=True)
        with wave.open(str(wav)) as handle:
            out.append((text, wav, handle.getnframes() / handle.getframerate()))
    return out


def samples(path: Path) -> list[float]:
    import numpy as np

    with wave.open(str(path)) as handle:
        data = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    return (data.astype(np.float32) / 32768.0).tolist()


def faster_cpu():
    from faster_whisper import WhisperModel

    model = WhisperModel("large-v3-turbo", device="cpu", compute_type="int8", local_files_only=True)

    def run(path: Path) -> str:
        segments, _ = model.transcribe(str(path), language="de", vad_filter=True, condition_on_previous_text=False,
                                       vad_parameters={"min_silence_duration_ms": 500})
        return " ".join(segment.text.strip() for segment in segments)

    return run


def openvino(device: str):
    import openvino_genai

    pipeline = openvino_genai.WhisperPipeline(str(OV_MODEL), device)

    def run(path: Path) -> str:
        result = pipeline.generate(samples(path), language="<|de|>", task="transcribe")
        return str(result).strip()

    return run


BACKENDS = {"faster-cpu": faster_cpu, "ov-cpu": lambda: openvino("CPU"), "ov-npu": lambda: openvino("NPU")}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("audio_dir")
    parser.add_argument("--backends", default="ov-npu")
    args = parser.parse_args()

    clips = prepare(Path(args.audio_dir))
    audio_total = sum(seconds for _, _, seconds in clips)
    print(f"{len(clips)} sentences, {audio_total:.1f} s of audio")
    for name in args.backends.split(","):
        started = time.monotonic()
        run = BACKENDS[name]()
        load = time.monotonic() - started
        run(clips[0][1])  # warm-up: the first call pays for setup the others do not
        errors, spent, cpu = [], 0.0, 0.0
        for text, path, _ in clips:
            cpu_before, wall_before = cpu_seconds(), time.monotonic()
            heard = run(path)
            spent += time.monotonic() - wall_before
            cpu += cpu_seconds() - cpu_before
            errors.append(wer(text, heard))
            if errors[-1] > 0:
                print(f"   {name} WER {errors[-1]:.2f}: {heard}", flush=True)
        print(f"{name:<11} load {load:6.1f} s | WER mean {statistics.mean(errors):.3f} | "
              f"real-time factor {spent / audio_total:.3f} | CPU {cpu:6.1f} s for {spent:5.1f} s wall "
              f"({cpu / spent:.1f} cores busy)", flush=True)


if __name__ == "__main__":
    main()
