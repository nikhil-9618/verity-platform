#!/usr/bin/env python3
"""Build a larger speaker-disjoint audio corpus for training the CNN detector.

This is still NOT ASVspoof or WaveFake. It widens the development corpus so the
detector can learn speaker and generator variation instead of one accent pair.

Real speech: LibriSpeech (OpenSLR 12, CC BY 4.0) through the Hugging Face
datasets-server. Train uses ``clean/train.100`` and ``clean/train.360``,
validation uses ``clean/validation`` and test uses ``clean/test``. LibriSpeech
keeps speaker IDs disjoint across those splits; the script checks again.

Synthetic speech: several separate systems so the test split measures unseen
voices.
  - Piper (local neural TTS), many voices and qualities, US and GB accents
  - Microsoft Edge neural voices (edge-tts)
  - Google Translate TTS (gTTS)

Output: 2-second WAV windows plus segments.jsonl
``{path, label, source_id, split}``. Downloaded data is not committed to Git.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ml.audio.features.features import SAMPLE_RATE, segment_for_model, window_bounds  # noqa: E402
from ml.audio.preprocessing.audio_io import decode_audio, normalize_waveform  # noqa: E402

HF_ROWS = "https://datasets-server.huggingface.co/rows?dataset=openslr/librispeech_asr"
PIPER_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"

# LibriSpeech split per corpus split.
REAL_SPLITS = {
    "train": ["clean/train.100", "clean/train.360"],
    "val": ["clean/validation"],
    "test": ["clean/test"],
}
REAL_SPEAKERS = {"train": 90, "val": 10, "test": 14}
CLIPS_PER_SPEAKER = {"train": 2, "val": 3, "test": 3}

# (voice name, quality, directory name, language path)
PIPER_VOICES = {
    "train": [
        ("lessac", "medium", "en_US-lessac-medium", "en/en_US"),
        ("amy", "medium", "en_US-amy-medium", "en/en_US"),
        ("kathleen", "low", "en_US-kathleen-low", "en/en_US"),
        ("bryce", "medium", "en_US-bryce-medium", "en/en_US"),
        ("hfc_female", "medium", "en_US-hfc_female-medium", "en/en_US"),
        ("ryan", "high", "en_US-ryan-high", "en/en_US"),
    ],
    "val": [
        ("joe", "medium", "en_US-joe-medium", "en/en_US"),
        ("ljspeech", "high", "en_US-ljspeech-high", "en/en_US"),
    ],
    # Unseen voices and unseen accents for the test split.
    "test": [
        ("jenny_dioco", "medium", "en_GB-jenny_dioco-medium", "en/en_GB"),
        ("northern_english_male", "medium", "en_GB-northern_english_male-medium", "en/en_GB"),
        ("norman", "medium", "en_US-norman-medium", "en/en_US"),
    ],
}

EDGE_VOICES = {
    "train": ["en-US-AriaNeural", "en-US-GuyNeural", "en-AU-NatashaNeural"],
    "val": ["en-IN-NeerjaNeural", "en-GB-RyanNeural"],
    # Unseen voices for the test split.
    "test": ["en-GB-SoniaNeural", "en-US-JennyNeural"],
}

# gTTS is one fixed voice, so it stays in train only. Test therefore measures
# unseen voices and unseen systems.
GTTS_CLIPS = {"train": 20, "val": 0, "test": 0}
CLIPS_PER_VOICE = {"train": 20, "val": 10, "test": 10}

TEXTS = [
    "The meeting is moved to Thursday afternoon, so please update the calendar and tell the team.",
    "I checked the invoice this morning and the total does not match the purchase order.",
    "We need a decision before the end of the day, because the supplier closes the order book tonight.",
    "The train leaves at half past seven, and the platform changes at the last minute.",
    "Please send the signed copy back to the office address that is printed on the first page.",
    "Our records show that the payment arrived on Monday, but the balance is still open.",
    "The weather will stay dry for the rest of the week, with light wind in the afternoon.",
    "He opened the window, looked at the street below, and waited for the car to arrive.",
    "This is a routine check, and no action is needed from you at this time.",
    "The report covers the last three months and lists every item that we reviewed.",
    "Your reservation has been updated, and no payment is required before you arrive.",
    "The support team will call you back on the number that is listed in your profile.",
    "We appreciate your patience while the maintenance team resolves the network fault.",
    "Kindly note that this message does not contain any confidential account information.",
    "The delivery is scheduled for Monday morning, and someone must sign for the package.",
    "Could you please confirm the new bank details before the transfer is released?",
    "The quarterly results are ready for review, and the board meets on Friday.",
    "Please confirm that the attached document opens correctly on your computer.",
    "The safety briefing starts at eight, and all visitors must attend it.",
    "Our office will close early today because of the public holiday.",
    "I left a short message about the revised schedule for next week's training.",
    "The parcel is at the front desk, and it needs a signature from you.",
    "The software update was installed overnight, and the system is stable now.",
    "Please review the attached invoice and send your comments by Friday afternoon.",
]


def log(*args) -> None:
    print(*args, flush=True)


def fetch_json(url: str, timeout: int = 90, attempts: int = 5) -> dict:
    import time
    import urllib.error

    req = urllib.request.Request(url, headers={"User-Agent": "deepfake-verification-research/0.2"})
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == attempts:
                raise
            wait = 20 * attempt
            log(f"  datasets-server {exc.code}; retry in {wait}s ({attempt}/{attempts})")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def download_file(url: str, dest: Path, timeout: int = 120) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "deepfake-verification-research/0.2"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        dest.write_bytes(response.read())


def write_segments(
    raw_path: Path,
    out_dir: Path,
    split: str,
    label: int,
    source_id: str,
    stem: str,
    rows: list[dict],
    min_rms: float = 0.004,
) -> int:
    decoded = decode_audio(raw_path, target_sr=SAMPLE_RATE, max_duration_seconds=40)
    samples = normalize_waveform(decoded.samples)
    count = 0
    usable = [(a, b) for a, b in window_bounds(len(samples), SAMPLE_RATE) if b - a == int(2.0 * SAMPLE_RATE)]
    for idx, (a, b) in enumerate(usable):
        chunk = segment_for_model(samples, a, b, SAMPLE_RATE)
        if float(np.sqrt(np.mean(chunk**2))) < min_rms:
            continue
        sub = "spoof" if label else "bonafide"
        target = out_dir / "segments" / split / sub / f"{stem}_{idx:02d}.wav"
        target.parent.mkdir(parents=True, exist_ok=True)
        sf.write(target, chunk, SAMPLE_RATE, subtype="PCM_16")
        rows.append(
            {
                "path": str(target.relative_to(out_dir)),
                "label": label,
                "source_id": source_id,
                "split": split,
                "start_seconds": round(a / SAMPLE_RATE, 3),
                "end_seconds": round(b / SAMPLE_RATE, 3),
            }
        )
        count += 1
    return count


def collect_real(split: str, target_speakers: int, raw_dir: Path, out_dir: Path, rows: list[dict]) -> list[str]:
    """Download clips for distinct LibriSpeech speakers and cut 2 s windows."""
    by_speaker: dict[str, list[dict]] = defaultdict(list)
    sources: list[str] = []
    page = 100
    for config_split in REAL_SPLITS[split]:
        offset = 0
        empty_pages = 0
        while len(by_speaker) < target_speakers and empty_pages < 3:
            url = f"{HF_ROWS}&config={config_split.split('/')[0]}&split={config_split.split('/')[1]}&offset={offset}&length={page}"
            try:
                data = fetch_json(url)
            except Exception as exc:  # noqa: BLE001
                log(f"  {config_split} page {offset} failed: {exc}")
                empty_pages += 1
                offset += page
                continue
            page_rows = data.get("rows") or []
            if not page_rows:
                break
            for item in page_rows:
                row = item.get("row") or {}
                speaker = str(row.get("speaker_id"))
                audio = row.get("audio") or []
                if not audio:
                    continue
                if len(by_speaker[speaker]) >= CLIPS_PER_SPEAKER[split]:
                    continue
                by_speaker[speaker].append({"speaker": speaker, "url": audio[0]["src"], "id": row.get("id")})
            offset += page
        log(f"  {config_split}: speakers so far {len(by_speaker)}")

    selected = list(by_speaker)[:target_speakers]
    jobs = [(spk, clip) for spk in selected for clip in by_speaker[spk]]

    def work(job: tuple[str, dict]) -> tuple[str, str] | None:
        speaker, clip = job
        raw_path = raw_dir / split / f"ls_{speaker}_{clip['id']}.flac"
        try:
            if not raw_path.exists():
                download_file(clip["url"], raw_path)
            return speaker, str(raw_path)
        except Exception as exc:  # noqa: BLE001
            log(f"  download failed {speaker}: {exc}")
            return None

    done = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(work, jobs))
    for item in results:
        if item is None:
            continue
        speaker, raw_path = item
        source_id = f"librispeech:spk:{speaker}"
        n = write_segments(Path(raw_path), out_dir, split, 0, source_id, Path(raw_path).stem, rows)
        done += n
        if source_id not in sources:
            sources.append(source_id)
    log(f"  {split}: {len(sources)} real speakers, {done} windows")
    return sources


def ensure_piper(voice: str, quality: str, dir_name: str, lang: str, cache: Path) -> Path:
    model = cache / f"{dir_name}.onnx"
    conf = cache / f"{dir_name}.onnx.json"
    base = f"{PIPER_BASE}/{lang}/{voice}/{quality}/{dir_name}"
    if not model.exists():
        download_file(f"{base}.onnx", model, timeout=300)
    if not conf.exists():
        download_file(f"{base}.onnx.json", conf, timeout=60)
    return model


def synthesize_piper(model: Path, text: str, dest: Path) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, "-m", "piper", "--model", str(model), "--output_file", str(dest)],
        input=text.encode("utf-8"),
        capture_output=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0 or not dest.exists():
        log(f"  piper failed: {proc.stderr.decode(errors='ignore')[:200]}")
        return False
    return True


def synthesize_edge(voice: str, text: str, dest: Path) -> bool:
    import edge_tts

    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(edge_tts.Communicate(text, voice).save(str(dest)))
        return dest.exists()
    except Exception as exc:  # noqa: BLE001
        log(f"  edge failed {voice}: {exc}")
        return False


def synthesize_gtts(text: str, dest: Path) -> bool:
    from gtts import gTTS

    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        gTTS(text, lang="en", slow=False).save(str(dest))
        return dest.exists()
    except Exception as exc:  # noqa: BLE001
        log(f"  gtts failed: {exc}")
        return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT / "datasets" / "audio_v2"))
    parser.add_argument("--voice-cache", default="/tmp/piper_voices")
    parser.add_argument("--clips-per-voice", type=int, default=0, help="0 uses CLIPS_PER_VOICE for the split")
    args = parser.parse_args()

    out_dir = Path(args.output)
    raw_dir = out_dir / "raw"
    cache = Path(args.voice_cache)
    rows: list[dict] = []
    sources: dict[str, list[str]] = {}

    for split in ("train", "val", "test"):
        log(f"Real speech: {split}")
        sources[split] = collect_real(split, REAL_SPEAKERS[split], raw_dir, out_dir, rows)

    for split in ("train", "val", "test"):
        log(f"Synthetic speech: {split} (Piper)")
        for voice, quality, dir_name, lang in PIPER_VOICES[split]:
            try:
                model = ensure_piper(voice, quality, dir_name, lang, cache)
            except Exception as exc:  # noqa: BLE001
                log(f"  voice download failed {dir_name}: {exc}")
                continue
            source_id = f"piper:{voice}"
            made = 0
            for idx in range(args.clips_per_voice or CLIPS_PER_VOICE[split]):
                text = TEXTS[(idx * 3 + len(voice)) % len(TEXTS)]
                wav = raw_dir / split / f"piper_{voice}_{idx}.wav"
                if not wav.exists() and not synthesize_piper(model, text, wav):
                    continue
                made += write_segments(wav, out_dir, split, 1, source_id, f"piper_{voice}_{idx}", rows)
            if made:
                sources[split].append(source_id)
            log(f"  piper {voice}: {made} windows")

    for split in ("train", "val", "test"):
        log(f"Synthetic speech: {split} (Edge)")
        for voice in EDGE_VOICES[split]:
            source_id = f"edge:{voice}"
            made = 0
            for idx in range(args.clips_per_voice or CLIPS_PER_VOICE[split]):
                text = TEXTS[(idx * 5 + len(voice)) % len(TEXTS)]
                dest = raw_dir / split / f"edge_{voice}_{idx}.mp3"
                if not dest.exists() and not synthesize_edge(voice, text, dest):
                    continue
                made += write_segments(dest, out_dir, split, 1, source_id, f"edge_{voice}_{idx}", rows)
            if made:
                sources[split].append(source_id)
            log(f"  edge {voice}: {made} windows")

    for split in ("train",):
        log(f"Synthetic speech: {split} (gTTS)")
        source_id = "gtts:google-en"
        made = 0
        for idx in range(GTTS_CLIPS[split]):
            text = TEXTS[(idx * 7 + 2) % len(TEXTS)]
            dest = raw_dir / split / f"gtts_{idx}.mp3"
            if not dest.exists() and not synthesize_gtts(text, dest):
                continue
            made += write_segments(dest, out_dir, split, 1, source_id, f"gtts_{idx}", rows)
        if made:
            sources[split].append(source_id)
        log(f"  gtts: {made} windows")

    seen: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        seen[row["source_id"]].add(row["split"])
    leaked = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
    if leaked:
        raise SystemExit(f"Refusing to write manifest with source leakage: {leaked}")

    manifest = out_dir / "segments.jsonl"
    with manifest.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")

    counts = {
        split: {
            "windows": sum(1 for r in rows if r["split"] == split),
            "bonafide": sum(1 for r in rows if r["split"] == split and r["label"] == 0),
            "spoof": sum(1 for r in rows if r["split"] == split and r["label"] == 1),
            "sources": len(sources.get(split) or []),
        }
        for split in ("train", "val", "test")
    }
    summary = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "kind": "development_calibration",
        "warning": (
            "Larger public development corpus. Not ASVspoof or WaveFake. Scores are development "
            "measurements, not a real-world benchmark."
        ),
        "sources": sources,
        "counts": counts,
        "licenses": {
            "librispeech": "LibriSpeech (OpenSLR 12) is CC BY 4.0; fetched from the Hugging Face datasets-server.",
            "piper": "Piper voices from rhasspy/piper-voices; see upstream model cards.",
            "edge": "Microsoft Edge read-aloud voices; use subject to Microsoft terms.",
            "gtts": "Google Translate TTS; use subject to Google terms.",
        },
    }
    (out_dir / "manifest.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    log(f"Wrote {len(rows)} windows to {manifest}")
    log(json.dumps(counts, indent=2))


if __name__ == "__main__":
    main()
