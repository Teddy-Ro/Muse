"""Optional laptop worker. Produces a JSON file for the normal playlist importer."""

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal, sparse
from sklearn.decomposition import TruncatedSVD
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import normalize

from engine import norm


def acoustic(path):
    """Compact spectral envelope, variation and onset features from a local file."""
    with sf.SoundFile(path) as f:
        sr = f.samplerate
        chunks = []
        for pct in (0.15, 0.48, 0.78):
            f.seek(max(0, min(len(f) - 12 * sr, int(pct * len(f)))))
            samples = f.read(12 * sr, always_2d=True, dtype="float32").mean(1)
            if len(samples) < sr or abs(samples).max() < 1e-6:
                continue
            g = math.gcd(sr, 16000)
            x = signal.resample_poly(samples, 16000 // g, sr // g)
            freq, _, spec = signal.stft(x, fs=16000, nperseg=1024, noverlap=768)
            power = np.abs(spec) ** 2
            edges = np.geomspace(35, 7950, 25)
            bands = np.array([power[(freq >= a) & (freq < b)].sum(0) for a, b in zip(edges, edges[1:])])
            bands = np.log1p(500 * bands / (bands.sum(0) + 1e-8))
            delta = np.maximum(np.diff(bands, axis=1), 0).mean(0)
            pulse = signal.correlate(delta - delta.mean(), delta - delta.mean(), mode="full")
            pulse = pulse[len(delta) - 1 :]
            period = np.array([pulse[i] / (pulse[0] + 1e-8) for i in range(19, 59, 4)])
            chunks.append(np.r_[bands.mean(1), bands.std(1), period])
    if not chunks:
        raise ValueError("Нет несущих звук фрагментов")
    return np.mean(chunks, axis=0)


def collaborative(path, records):
    # Rows may represent independent listeners, playlists or sessions.
    people, counts = {}, Counter()
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            artist, title = row["artist"].strip(), row["title"].strip()
            if not artist or not title or not row["user"]:
                continue
            key = (norm(artist), norm(title))
            person = people.setdefault(row["user"], len(people))
            records.setdefault(key, dict(artist=artist, title=title))
            counts[key, person] += max(0, float(row.get("count") or 1))
    ids = {k: i for i, k in enumerate(records)}
    if len(people) < 2 or len(ids) < 2:
        raise ValueError("Нужны хотя бы два слушателя или плейлиста и два трека")
    matrix = sparse.csr_matrix(
        (
            [math.log1p(x) for x in counts.values()],
            ([ids[k] for k, _ in counts], [p for _, p in counts]),
        ),
        shape=(len(ids), len(people)),
        dtype=np.float32,
    )
    x = normalize(normalize(matrix, axis=0))
    model = TruncatedSVD(n_components=min(32, min(x.shape) - 1), random_state=42, n_iter=6)
    vectors = normalize(model.fit_transform(x))
    pop = np.log1p(matrix.getnnz(axis=1))
    cohort = hashlib.sha256(vectors.tobytes()).hexdigest()[:12]
    for i, record in enumerate(records.values()):
        if pop[i]:
            record["cf"] = vectors[i].astype(float).round(5).tolist()
            record["cohort"] = cohort
            record["popularity"] = round(float(pop[i] / pop.max()), 4)


def analyze(manifest, records):
    dataset = []
    with manifest.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            key = (norm(row["artist"]), norm(row["title"]))
            try:
                x = acoustic(manifest.parent / row["path"])
            except (RuntimeError, OSError, ValueError) as err:
                print("Пропущен", row["path"], err)
                continue
            dataset.append((key, x, row.get("ai_label", "")))
            records.setdefault(key, dict(artist=row["artist"], title=row["title"]))
    if not dataset:
        return
    vectors = np.array([x for _, x, _ in dataset])
    # Use one common scale per batch. Keep the batch id with each vector.
    tag = "spec-" + hashlib.sha256(vectors.tobytes()).hexdigest()[:12]
    scaled = (vectors - vectors.mean(0)) / np.maximum(vectors.std(0), 0.05)
    labels = np.array([a for _, _, a in dataset])
    labelled = np.isin(labels, ["0", "1"])
    model = None
    if min(sum(labels == "0"), sum(labels == "1")) >= 10:
        model = LogisticRegression(alpha=1 / 0.15, class_weight="balanced").fit(
            scaled[labelled], labels[labelled]
        )
    for i, (key, _, label) in enumerate(dataset):
        rec = records[key]
        rec.update(model=tag, vector=scaled[i].round(4).tolist())
        if labelled[i]:
            rec.update(ai=float(label), aiReason="Ручная разметка")
        elif model is not None:
            rec.update(
                ai=round(float(model.predict_proba(scaled[i : i + 1])[0, 1]), 4),
                aiReason="Экспериментальная оценка по спектру на твоей разметке",
            )


def write_features(records, path):
    """Write one track at a time for a bounded-memory upload to the VPS."""
    with path.open("w", encoding="utf-8") as output:
        if path.suffix.lower() == ".jsonl":
            for row in records.values():
                print(
                    json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
                    file=output,
                )
        else:
            json.dump(list(records.values()), output, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--listens", type=Path)
    p.add_argument("--audio", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    data = {}
    if args.listens:
        collaborative(args.listens, data)
    if args.audio:
        analyze(args.audio, data)
    if not data:
        p.error("Передай --listens и/или --audio с данными")
    write_features(data, args.out)
    print("Записано:", len(data))
