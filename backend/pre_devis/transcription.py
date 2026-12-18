import os
from functools import lru_cache
from io import BytesIO
from threading import Lock


MAX_AUDIO_BYTES = 12 * 1024 * 1024
_lock = Lock()
_VOCABULAIRE = "Somfy, RAL, PVC, aluminium, galandage, dormant, baie vitrée, vantail, volet roulant."


@lru_cache(maxsize=1)
def _modele():
    from faster_whisper import WhisperModel

    return WhisperModel(os.environ.get("WHISPER_MODELE", "small"), device="cpu", compute_type="int8")


def transcrire(audio: bytes) -> str:
    with _lock:
        segments, _ = _modele().transcribe(
            BytesIO(audio),
            language="fr",
            task="transcribe",
            vad_filter=True,
            condition_on_previous_text=False,
            hotwords=_VOCABULAIRE,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
