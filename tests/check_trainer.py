"""Run with the optional trainer environment from the project root."""

import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

import trainer


def check():
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        (tmp / "listens.csv").write_text(
            "user,artist,title,count\na,A,A,2\na,B,B,3\nb,A,A,2\nb,B,B,5\nc,C,C,9\nd,D,D,7\n"
        )
        data = {}
        trainer.collaborative(tmp / "listens.csv", data)
        assert np.dot(data["a", "a"]["cf"], data["b", "b"]["cf"]) > 0.9
        assert np.dot(data["a", "a"]["cf"], data["c", "c"]["cf"]) < 0.1
        rng = np.random.default_rng(1)
        with (tmp / "manifest.csv").open("w") as f:
            print("artist,title,path,ai_label", file=f)
            for i in range(21):
                sf.write(tmp / f"{i}.wav", rng.normal(0, 0.025, 32000), 16000)
                print("Test," + str(i) + "," + str(i) + ".wav," + (str(i % 2) if i < 20 else ""), file=f)
        trainer.analyze(tmp / "manifest.csv", data)
        assert 0 <= data["test", "20"]["ai"] <= 1
        assert len(data["test", "20"]["vector"]) == 58
        trainer.write_features(data, tmp / "test.jsonl")
        assert len((tmp / "test.jsonl").read_text().splitlines()) == 25
        print("OK · SVD, спектральные признаки, классификатор")


if __name__ == "__main__":
    check()
