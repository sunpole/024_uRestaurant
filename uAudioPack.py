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


# Automatically import the known archive already downloaded by the player.
# No GitHub asset repository, network requests or uploads.
import hashlib

ASSET_NAME = "uRestaurant_Audio_1.0.zip"
ASSET_SHA256 = "138801f0335d775f6cff63295ef9fd5d673e9c0862f55044529a6dde7a0106a3"

def find_local_pack(root, folders=None):
    if load_local(root):
        return "LOCAL"
    root = Path(root)
    if folders is None:
        folders = (root, Path.home() / "Downloads", root.parent.parent / "uAudio")
    for folder in folders:
        try:
            candidates = sorted(Path(folder).glob("uRestaurant_Audio_1.0*.zip"))
        except OSError:
            continue
        for path in candidates:
            try:
                if not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
                    continue
                if hashlib.sha256(path.read_bytes()).hexdigest() != ASSET_SHA256:
                    continue
                if import_pack(root, path) == len(KEYS):
                    return "IMPORTED"
            except (OSError, ValueError, EOFError, RuntimeError, wave.Error, zipfile.BadZipFile):
                continue
    return "NOT_FOUND"


def load_bundled(root):
    """Use only the complete bundled original pack, never a partial mix."""
    folder = Path(root) / "web" / "audio" / "original"
    try:
        result = {}
        for key in KEYS:
            path = folder / (key + ".wav")
            if path.stat().st_size > MAX_BYTES:
                return {}
            result[key] = validate(path.read_bytes())
        return result
    except (OSError, ValueError, EOFError, RuntimeError, wave.Error):
        return {}

def active_pack(root):
    return load_bundled(root) or load_local(root)
