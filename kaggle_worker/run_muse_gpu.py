#!/usr/bin/env python3
"""Kaggle 2x NVIDIA Tesla T4 GPU entrypoint for Muse RecSys v2 Audio Worker.

Reads secrets from `kaggle_secrets.UserSecretsClient` (falling back to environment
variables for local dry-runs / CI):
  - RCLONE_CONF    : raw rclone.conf text OR base64-encoded rclone.conf
  - GDRIVE_REMOTE  : e.g. "gdrive:muse/audio"
  - MUSE_URL       : optional https://your-muse.example/api/features
  - MUSE_PASSWORD  : optional Muse password (used with MUSE_URL)
  - MUSE_MODELS    : optional model list (default "clap,effnet")
  - MUSE_LIMIT     : optional max tracks per Kaggle run
  - MUSE_PREVIEWS  : optional "1" to enable 30s Deezer/iTunes preview fallback
"""

from __future__ import annotations

import base64
import gzip
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Populated automatically by `.github/workflows/kaggle-audio-worker.yml` (or
# `python kaggle_worker/run_muse_gpu.py --bundle worker/audio_worker.py`) before
# `kaggle kernels push -p kaggle_worker`, because Kaggle `script` kernels only
# upload the single `code_file` (`run_muse_gpu.py`).
EMBEDDED_WORKER_GZ_B64 = ""


def get_secret(name: str, default: str = "") -> str:
    """Read a secret from Kaggle UserSecretsClient with env var fallback."""
    try:
        from kaggle_secrets import UserSecretsClient  # type: ignore

        val = UserSecretsClient().get_secret(name)
        if val:
            return str(val).strip()
    except Exception:
        pass
    return os.environ.get(name, default).strip()


def decode_rclone_conf(raw: str) -> str:
    """Accept either plain INI rclone.conf text or a base64-encoded string."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("RCLONE_CONF secret is empty")
    if "[" in text and "]" in text and "=" in text:
        return text + ("\n" if not text.endswith("\n") else "")
    try:
        decoded = base64.b64decode(text, validate=True).decode("utf-8")
        if "[" in decoded and "]" in decoded:
            return decoded + ("\n" if not decoded.endswith("\n") else "")
    except Exception:
        pass
    return text + ("\n" if not text.endswith("\n") else "")


def resolve_meta_candidates(gdrive_remote: str, filename: str) -> list[str]:
    """Return candidate GDrive meta paths matching both `muse/gdrive.py` styles."""
    remote = gdrive_remote.rstrip("/")
    sub = f"{remote}/_meta/{filename}"
    if ":" in remote:
        prefix, rest = remote.split(":", 1)
        parts = [p for p in rest.split("/") if p]
        parent = "/".join(parts[:-1]) if len(parts) > 1 else ""
        sibling = f"{prefix}:{parent}/meta/{filename}" if parent else f"{prefix}:meta/{filename}"
    else:
        sibling = f"{Path(remote).parent}/meta/{filename}"
    return [sub, sibling] if sub != sibling else [sub]


def ensure_rclone() -> str:
    existing = shutil.which("rclone")
    if existing:
        return existing
    print("[kaggle] Installing rclone...")
    subprocess.run(
        [
            "bash",
            "-lc",
            "curl -fsSL https://rclone.org/install.sh | bash || "
            "(apt-get update -qq && apt-get install -y -qq rclone)",
        ],
        check=True,
    )
    found = shutil.which("rclone")
    if not found:
        raise RuntimeError("Failed to install rclone")
    return found


def ensure_python_deps() -> None:
    pkgs = ["transformers", "torchaudio", "umap-learn", "soundfile", "accelerate"]
    missing = []
    check_imports = {
        "transformers": "transformers",
        "torchaudio": "torchaudio",
        "umap-learn": "umap",
        "soundfile": "soundfile",
        "accelerate": "accelerate",
    }
    for pkg, mod in check_imports.items():
        try:
            __import__(mod)
        except ImportError:
            missing.append(pkg)
    if missing:
        print(f"[kaggle] Installing Python packages: {', '.join(missing)}")
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", *missing],
            check=True,
        )


def encode_worker_bundle(worker_path: Path) -> str:
    """Compress and base64-encode `worker/audio_worker.py` for single-file Kaggle push."""
    raw = Path(worker_path).read_bytes()
    return base64.b64encode(gzip.compress(raw, compresslevel=9)).decode("ascii")


def bundle_worker_into_script(script_path: Path, worker_path: Path) -> int:
    """Inject gzip+base64 `worker/audio_worker.py` into `EMBEDDED_WORKER_GZ_B64`."""
    payload = encode_worker_bundle(worker_path)
    src = Path(script_path).read_text(encoding="utf-8")
    pattern = re.compile(r'^EMBEDDED_WORKER_GZ_B64\s*=\s*"[^"]*"', re.MULTILINE)
    updated, count = pattern.subn(f'EMBEDDED_WORKER_GZ_B64 = "{payload}"', src, count=1)
    if count != 1:
        raise RuntimeError("EMBEDDED_WORKER_GZ_B64 placeholder not found in run_muse_gpu.py")
    Path(script_path).write_text(updated, encoding="utf-8")
    return len(payload)


def materialize_embedded_worker(dst_dir: Path, payload: str | None = None) -> Path:
    """Decompress `EMBEDDED_WORKER_GZ_B64` into `dst_dir/audio_worker.py`."""
    data = EMBEDDED_WORKER_GZ_B64 if payload is None else payload
    if not data or not data.strip():
        raise FileNotFoundError("Embedded audio_worker.py payload is empty")
    raw = gzip.decompress(base64.b64decode(data.strip()))
    out = Path(dst_dir) / "audio_worker.py"
    out.write_bytes(raw)
    return out


def locate_worker_script(
    temp_dir: Path | None = None,
    *,
    search_candidates: list[Path] | None = None,
    embedded_payload: str | None = None,
) -> Path:
    here = Path(__file__).resolve().parent
    candidates = (
        search_candidates
        if search_candidates is not None
        else [
            here / "audio_worker.py",
            here.parent / "worker" / "audio_worker.py",
            Path("/kaggle/working/audio_worker.py"),
            Path("/kaggle/src/audio_worker.py"),
        ]
    )
    for cand in candidates:
        if cand.is_file():
            return cand

    payload = EMBEDDED_WORKER_GZ_B64 if embedded_payload is None else embedded_payload
    if payload and payload.strip():
        target_dir = temp_dir or Path(tempfile.mkdtemp(prefix="muse_worker_src_"))
        return materialize_embedded_worker(target_dir, payload)

    raise FileNotFoundError(
        "audio_worker.py not found on disk and EMBEDDED_WORKER_GZ_B64 is empty. "
        "Bundle it before pushing with: "
        "python kaggle_worker/run_muse_gpu.py --bundle worker/audio_worker.py"
    )


def download_pending_manifest(
    rclone_bin: str,
    rclone_conf: Path,
    gdrive_remote: str,
    dst: Path,
) -> tuple[bool, str]:
    """Try downloading `pending_audio.json` from `_meta/` or sibling `meta/`.

    Returns `(found, matched_features_upload_remote)`.
    """
    candidates = resolve_meta_candidates(gdrive_remote, "pending_audio.json")
    upload_targets = resolve_meta_candidates(gdrive_remote, "features_delta.jsonl")

    for src, upload_dst in zip(candidates, upload_targets):
        res = subprocess.run(
            [rclone_bin, "copyto", "--config", str(rclone_conf), src, str(dst)],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and dst.is_file() and dst.stat().st_size > 0:
            print(f"[kaggle] Downloaded pending manifest from {src}")
            return True, upload_dst
    return False, upload_targets[0]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) == 2 and args[0] == "--bundle":
        n = bundle_worker_into_script(Path(__file__).resolve(), Path(args[1]).resolve())
        print(f"[kaggle] Embedded {args[1]} into {Path(__file__).name} ({n} base64 chars)")
        return 0

    rclone_conf_raw = get_secret("RCLONE_CONF")
    gdrive_remote = get_secret("GDRIVE_REMOTE")
    muse_url = get_secret("MUSE_URL")
    muse_password = get_secret("MUSE_PASSWORD")
    models = get_secret("MUSE_MODELS", "clap,effnet")
    limit = get_secret("MUSE_LIMIT", "")
    use_previews = get_secret("MUSE_PREVIEWS", "").lower() in ("1", "true", "yes")

    if not rclone_conf_raw or not gdrive_remote:
        raise SystemExit(
            "Required Kaggle Secrets missing: configure RCLONE_CONF and GDRIVE_REMOTE."
        )

    rclone_bin = ensure_rclone()
    ensure_python_deps()

    with tempfile.TemporaryDirectory(prefix="muse_kaggle_") as tmp_str:
        tmp = Path(tmp_str)
        worker_script = locate_worker_script(temp_dir=tmp)
        rclone_conf = tmp / "rclone.conf"
        rclone_conf.write_text(decode_rclone_conf(rclone_conf_raw), encoding="utf-8")
        rclone_conf.chmod(0o600)

        manifest_path = tmp / "pending_audio.json"
        out_path = tmp / "features_delta.jsonl"

        found, upload_remote = download_pending_manifest(
            rclone_bin, rclone_conf, gdrive_remote, manifest_path
        )
        if not found:
            print("[kaggle] No pending_audio.json found on GDrive; writing empty manifest for presets.")
            manifest_path.write_text("[]\n", encoding="utf-8")
        else:
            try:
                items = json.loads(manifest_path.read_text(encoding="utf-8"))
                count = len(items) if isinstance(items, list) else len(items.get("tracks", []))
                print(f"[kaggle] Pending audio tracks in manifest: {count}")
            except Exception as err:
                print(f"[kaggle] Warning: could not parse manifest preview: {err}")

        cmd = [
            sys.executable,
            str(worker_script),
            "--manifest",
            str(manifest_path),
            "--out",
            str(out_path),
            "--device",
            "auto",
            "--models",
            models,
            "--gdrive-remote",
            gdrive_remote,
            "--rclone-conf",
            str(rclone_conf),
            "--upload-remote",
            upload_remote,
            "--compute-map",
        ]
        if limit.isdigit() and int(limit) > 0:
            cmd.extend(["--limit", limit])
        if use_previews:
            cmd.append("--previews")
        if muse_url:
            cmd.extend(["--push-url", muse_url])
            if muse_password:
                cmd.extend(["--push-password", muse_password])

        print("[kaggle] Launching audio_worker.py...")
        subprocess.run(cmd, check=True)
        print(f"[kaggle] Completed successfully. Features uploaded to {upload_remote}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
