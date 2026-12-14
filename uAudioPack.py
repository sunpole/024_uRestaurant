"""Local sound packs: never publish the imported assets via Git."""
import io
import os
from pathlib import Path
import tempfile
import wave
import zipfile

KEYS = ("ui_click","order_new","order_claim","ingredient_add","liquid_pour","refill","heat_start","heat_ready","warning","order_success","error","shift_complete")
FALLBACK = dict(zip(KEYS, ("tap","ready","tap","tap","tap","refill","tap","ready","warning","success","error","success")))
MAX_BYTES = 8 * 1024 * 1024

def pack_path(root):
    return Path(root) / "local_audio" / "pack.zip"

def validate(data):
    with wave.open(io.BytesIO(data), "rb") as w:
        if w.getframerate() != 48000 or w.getsampwidth() != 2 or w.getnchannels() not in (1, 2) or not 0 < w.getnframes() <= 48000 * 15:
            raise ValueError("Expected 48 kHz PCM16 mono/stereo, at most 15 seconds")
        if len(w.readframes(w.getnframes())) != w.getnframes()*w.getnchannels()*2:
            raise ValueError("Truncated WAV")
    return data

def read_pack(path):
    result = {}
    with zipfile.ZipFile(path) as z:
        for key in KEYS:
            name = "game_48k_16bit/" + key + ".wav"
            matches = [i for i in z.infolist() if i.filename == name or i.filename.endswith("/"+name)]
            if len(matches) != 1 or matches[0].file_size > MAX_BYTES:
                raise ValueError("Missing, duplicate or oversized: " + name)
            result[key] = validate(z.read(matches[0]))
    return result

def load_local(root):
    try:
        return read_pack(pack_path(root))
    except (OSError, ValueError, EOFError, RuntimeError, wave.Error, zipfile.BadZipFile):
        return {}

def import_pack(root, source):
    files = read_pack(source)
    target = pack_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(suffix=".zip", dir=target.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for key, data in files.items():
                z.writestr("game_48k_16bit/" + key + ".wav", data)
        read_pack(name)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    return len(files)

# Private, version-pinned release. No tokens or CLI output are logged.
import hashlib
import shutil
import subprocess

ASSET_REPO = "sunpole/uAudio-assets"
ASSET_TAG = "urestaurant-audio-1.0"
ASSET_NAME = "uRestaurant_Audio_1.0.zip"
ASSET_SHA256 = "138801f0335d775f6cff63295ef9fd5d673e9c0862f55044529a6dde7a0106a3"

def sync_github(root):
    if load_local(root):
        return "LOCAL"
    gh = shutil.which("gh")
    if not gh:
        return "GH_NOT_INSTALLED"
    env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_HOST="github.com", GH_NO_UPDATE_NOTIFIER="1")
    def run(*args):
        return subprocess.run([gh, *args], env=env, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=60, check=False)
    try:
        private = run("api", "repos/" + ASSET_REPO, "--jq", ".private")
        if private.returncode or private.stdout.strip() != b"true":
            return "PRIVATE_REPO_UNAVAILABLE"
        with tempfile.TemporaryDirectory() as td:
            result = run("release", "download", ASSET_TAG, "--repo", ASSET_REPO,
                         "--pattern", ASSET_NAME, "--dir", td)
            path = Path(td) / ASSET_NAME
            if result.returncode or not path.is_file():
                return "DOWNLOAD_UNAVAILABLE"
            if path.stat().st_size > 16 * 1024 * 1024 or hashlib.sha256(path.read_bytes()).hexdigest() != ASSET_SHA256:
                return "HASH_MISMATCH"
            if import_pack(root, path) != len(KEYS):
                return "INVALID_PACK"
        return "DOWNLOADED"
    except (OSError, ValueError, EOFError, RuntimeError, wave.Error, zipfile.BadZipFile, subprocess.SubprocessError):
        return "SYNC_FAILED"
