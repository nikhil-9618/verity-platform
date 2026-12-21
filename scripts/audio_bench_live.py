"""Build a labelled audio test set and score it with a live backend.

Real voices: LibriSpeech validation clips (CC BY 4.0), one clip per distinct
speaker, fetched from the Hugging Face datasets-server.

AI voices: three separate text-to-speech systems.
  - Piper (local neural TTS, two voices that are not in the training corpus)
  - Microsoft Edge neural voices (edge-tts)
  - Google Translate TTS (gTTS)

Each clip is uploaded to the live API as AUDIO, analyzed, and the result is
appended to the results file. Progress is resumable: clips that already have a
result are skipped.

Usage:
  python3 scripts/audio_bench_live.py build [--real N] [--per-system N]
  python3 scripts/audio_bench_live.py run [--limit N]
  python3 scripts/audio_bench_live.py report
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

API = os.environ.get("LIVE_API", "https://verity-platform-api.onrender.com").rstrip("/")
BASE = f"{API}/api/v1"
OUT = Path(os.environ.get("BENCH_DIR", "datasets/bench_audio"))
MANIFEST = OUT / "manifest.jsonl"
RESULTS = OUT / "results.jsonl"
PASSWORD = "Str0ngPass!2026!"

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
]

PIPER_VOICES = [
    ("en_GB-alan-medium", "en/en_GB/alan/medium/en_GB-alan-medium"),
    ("en_US-ryan-high", "en/en_US/ryan/high/en_US-ryan-high"),
]
EDGE_VOICES = [
    "en-US-AriaNeural",
    "en-GB-RyanNeural",
    "en-AU-NatashaNeural",
    "en-IN-NeerjaNeural",
]
HF_ROWS = "https://datasets-server.huggingface.co/rows?dataset=openslr/librispeech_asr&config=clean&split=validation"


def log(*a) -> None:
    print(*a, flush=True)


# ---------------------------------------------------------------- build
def fetch_real(count: int) -> list[dict]:
    entries: list[dict] = []
    seen: set[str] = set()
    for offset in (0, 60, 200, 400, 800, 1500, 2500, 4000, 6000, 9000, 12000):
        if len(entries) >= count:
            break
        url = f"{HF_ROWS}&offset={offset}&length=100"
        try:
            rows = json.loads(urllib.request.urlopen(url, timeout=90).read())["rows"]
        except Exception as exc:  # noqa: BLE001
            log(f"  hf page {offset} failed: {exc}")
            continue
        for row in rows:
            r = row["row"]
            spk = str(r.get("speaker_id"))
            if spk in seen:
                continue
            audio = r["audio"][0] if isinstance(r["audio"], list) else r["audio"]
            seen.add(spk)
            entries.append({"label": "REAL", "system": "librispeech", "speaker": spk, "url": audio["src"]})
            if len(entries) >= count:
                break
    return entries


def download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "audio-bench/1.0"})
    with urllib.request.urlopen(req, timeout=180) as resp, open(dest, "wb") as fh:
        fh.write(resp.read())


def build_piper(per_system: int) -> list[dict]:
    model_dir = OUT / "models"
    model_dir.mkdir(parents=True, exist_ok=True)
    entries: list[dict] = []
    for voice, rel in PIPER_VOICES:
        onnx = model_dir / f"{voice}.onnx"
        conf = model_dir / f"{voice}.onnx.json"
        for path, suffix in ((onnx, ".onnx"), (conf, ".onnx.json")):
            if not path.exists():
                url = f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{rel}{suffix}"
                log(f"  download {url}")
                download(url, path)
    for i in range(per_system):
        voice = PIPER_VOICES[i % len(PIPER_VOICES)][0]
        text = TEXTS[i % len(TEXTS)]
        dest = OUT / "ai" / f"piper_{voice}_{i}.wav"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            cmd = [sys.executable, "-m", "piper", "--model", str(model_dir / f"{voice}.onnx"), "--output_file", str(dest)]
            res = subprocess.run(cmd, input=text.encode(), capture_output=True, timeout=300)
            if res.returncode != 0 or not dest.exists():
                log(f"  piper failed {voice}: {res.stderr.decode()[-300:]}")
                continue
        entries.append({"label": "AI", "system": f"piper:{voice}", "speaker": voice, "path": str(dest)})
    return entries


def build_edge(per_system: int) -> list[dict]:
    import edge_tts

    async def one(text: str, voice: str, dest: Path) -> None:
        await edge_tts.Communicate(text, voice).save(str(dest))

    entries: list[dict] = []
    for i in range(per_system):
        voice = EDGE_VOICES[i % len(EDGE_VOICES)]
        dest = OUT / "ai" / f"edge_{voice}_{i}.mp3"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            try:
                asyncio.run(one(TEXTS[i % len(TEXTS)], voice, dest))
            except Exception as exc:  # noqa: BLE001
                log(f"  edge failed {voice}: {exc}")
                continue
        entries.append({"label": "AI", "system": f"edge:{voice}", "speaker": voice, "path": str(dest)})
    return entries


def build_gtts(per_system: int) -> list[dict]:
    from gtts import gTTS

    entries: list[dict] = []
    for i in range(per_system):
        dest = OUT / "ai" / f"gtts_{i}.mp3"
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            try:
                gTTS(TEXTS[i % len(TEXTS)], lang="en", slow=False).save(str(dest))
            except Exception as exc:  # noqa: BLE001
                log(f"  gtts failed: {exc}")
                continue
        entries.append({"label": "AI", "system": "gtts", "speaker": "google", "path": str(dest)})
    return entries


def cmd_build(args) -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "real").mkdir(parents=True, exist_ok=True)
    (OUT / "ai").mkdir(parents=True, exist_ok=True)
    entries: list[dict] = []

    log(f"real voices: fetching {args.real} distinct LibriSpeech speakers")
    for item in fetch_real(args.real):
        dest = OUT / "real" / f"ls_{item['speaker']}_{uuid.uuid4().hex[:6]}.flac"
        try:
            download(item["url"], dest)
        except Exception as exc:  # noqa: BLE001
            log(f"  download failed spk {item['speaker']}: {exc}")
            continue
        entries.append({"label": "REAL", "system": "librispeech", "speaker": item["speaker"], "path": str(dest)})
    log(f"  real clips: {len(entries)}")

    log("AI voices: piper")
    entries += build_piper(args.per_system)
    log("AI voices: edge")
    entries += build_edge(args.per_system)
    log("AI voices: gtts")
    entries += build_gtts(args.per_system)

    with open(MANIFEST, "w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps(e) + "\n")
    log(f"manifest {MANIFEST}: {len(entries)} clips")
    return 0


# ---------------------------------------------------------------- run
def call(method: str, path: str, token: str | None = None, body=None, timeout=120):
    url = f"{BASE}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        return resp.status, (json.loads(raw) if raw else None)


def upload(token: str, path: str):
    boundary = "----bench" + uuid.uuid4().hex
    name = os.path.basename(path)
    with open(path, "rb") as fh:
        content = fh.read()
    parts = [f"--{boundary}\r\nContent-Disposition: form-data; name=\"media_type\"\r\n\r\nAUDIO\r\n".encode()]
    parts.append(
        (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{name}\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
    )
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    req = urllib.request.Request(
        f"{BASE}/media/upload",
        data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return resp.status, json.loads(resp.read())


def poll(token: str, analysis_id: int, timeout=240):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        _, detail = call("GET", f"/analysis/{analysis_id}", token)
        last = detail
        if detail.get("status") in ("COMPLETED", "FAILED"):
            return detail
        time.sleep(4)
    return last


def done_paths() -> set[str]:
    if not RESULTS.exists():
        return set()
    out = set()
    for line in RESULTS.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("status") == "COMPLETED" and row.get("score") is not None:
            out.add(row["path"])
    return out


def cmd_run(args) -> int:
    entries = [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]
    done = done_paths()
    todo = [e for e in entries if e["path"] not in done]
    if args.limit:
        todo = todo[: args.limit]
    log(f"todo {len(todo)} of {len(entries)} (done {len(done)})")
    if not todo:
        return 0

    email = f"bench-{int(time.time())}@example.com"
    call("POST", "/auth/register", body={"full_name": "Audio Bench", "email": email, "password": PASSWORD})
    _, login = call("POST", "/auth/login", body={"email": email, "password": PASSWORD})
    token = login["access_token"]

    failures = 0
    for i, e in enumerate(todo, 1):
        row = dict(e)
        try:
            _, media = upload(token, e["path"])
            _, job = call("POST", "/audio/analyze", token, body={"media_id": media["id"]})
            detail = poll(token, job["analysis_id"])
            res = detail.get("audio_result") or {}
            row.update(
                status=detail.get("status"),
                duration=media.get("duration_seconds"),
                classification=res.get("classification"),
                score=res.get("score"),
                model=res.get("model_version"),
                error=detail.get("error_message"),
            )
            if detail.get("status") != "COMPLETED" or not res:
                failures += 1
        except Exception as exc:  # noqa: BLE001
            row.update(status="ERROR", error=str(exc))
            failures += 1
        with open(RESULTS, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        log(
            f"[{i}/{len(todo)}] {row['label']} {row['system']} dur={row.get('duration')} "
            f"-> {row.get('classification')} {row.get('score')} ({row.get('status')})"
        )
    return 1 if failures else 0


# ---------------------------------------------------------------- report
def rate(values) -> float:
    values = list(values)
    return (sum(1 for v in values if v) / len(values) * 100.0) if values else 0.0


def cmd_report(args) -> int:
    rows = [json.loads(l) for l in RESULTS.read_text(encoding="utf-8").splitlines() if l.strip()]
    ok = [r for r in rows if r.get("status") == "COMPLETED" and r.get("score") is not None]
    real = [r for r in ok if r["label"] == "REAL"]
    ai = [r for r in ok if r["label"] == "AI"]
    failed = [r for r in rows if r.get("status") != "COMPLETED"]

    def stats(group):
        n = len(group)
        sus = sum(1 for r in group if r["classification"] == "SUSPICIOUS")
        gen = sum(1 for r in group if r["classification"] == "GENUINE")
        inc = sum(1 for r in group if r["classification"] == "INCONCLUSIVE")
        scores = sorted(r["score"] for r in group)
        med = scores[n // 2] if n else None
        return dict(n=n, suspicious=sus, genuine=gen, inconclusive=inc, median_score=med)

    print(json.dumps({"total_scored": len(ok), "failed": len(failed)}, indent=None))
    rs, ais = stats(real), stats(ai)
    print(f"REAL n={rs['n']} SUSPICIOUS={rs['suspicious']} INCONCLUSIVE={rs['inconclusive']} GENUINE={rs['genuine']} median={rs['median_score']}")
    print(f"AI   n={ais['n']} SUSPICIOUS={ais['suspicious']} INCONCLUSIVE={ais['inconclusive']} GENUINE={ais['genuine']} median={ais['median_score']}")
    print(f"FALSE ALARM RATE (real flagged SUSPICIOUS): {rate(r['classification']=='SUSPICIOUS' for r in real):.1f}%")
    print(f"FALSE ALARM incl. INCONCLUSIVE:             {rate(r['classification']!='GENUINE' for r in real):.1f}%")
    print(f"DETECTION RATE (AI flagged SUSPICIOUS):     {rate(r['classification']=='SUSPICIOUS' for r in ai):.1f}%")
    print(f"DETECTION incl. INCONCLUSIVE:               {rate(r['classification']!='GENUINE' for r in ai):.1f}%")
    systems = sorted({r["system"].split(":")[0] for r in ai})
    for sysname in systems:
        group = [r for r in ai if r["system"].startswith(sysname)]
        s = stats(group)
        print(
            f"  AI {sysname}: n={s['n']} suspicious={s['suspicious']} inconclusive={s['inconclusive']} "
            f"genuine={s['genuine']} median={s['median_score']} detection={rate(r['classification']=='SUSPICIOUS' for r in group):.0f}%"
        )
    if failed:
        for r in failed[:10]:
            print(f"  FAILED {r['label']} {r['system']} {r.get('status')} {r.get('error')}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--real", type=int, default=12)
    b.add_argument("--per-system", type=int, default=6)
    r = sub.add_parser("run")
    r.add_argument("--limit", type=int, default=0)
    sub.add_parser("report")
    args = ap.parse_args()
    return {"build": cmd_build, "run": cmd_run, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
