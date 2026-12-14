from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.database import Database
from core.translator import Translator

db = Database(tempfile.mktemp(suffix=".db"))
translator = Translator(db)
samples = [
    "serendipity",
    "latent representation",
    "The results suggest that the proposed method outperforms the baselines.",
]
for sample in samples:
    started = time.time()
    try:
        result = translator.translate(sample)
        print(
            "OK",
            round(time.time() - started, 2),
            result.provider,
            "|",
            result.translation[:80],
            "| phonetic=",
            result.phonetic,
            "| kind=",
            result.kind,
        )
    except Exception as exc:  # noqa: BLE001 - diagnostic script
        print("ERR", type(exc).__name__, exc)
