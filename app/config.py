"""Runtime config for piOther. No secrets in git."""

from __future__ import annotations

import os
from pathlib import Path

# Repo root on piOther: /home/pi/story_generator
ROOT = Path(__file__).resolve().parent.parent

STORY_DATA_DIR = Path(
    os.environ.get("STORY_DATA_DIR", str(ROOT / "data"))
).resolve()

REGISTRY_PATH = STORY_DATA_DIR / "app.sqlite"
STORIES_DIR = STORY_DATA_DIR / "stories"

OLLAMA_BASE_URL = os.environ.get(
    "OLLAMA_BASE_URL", "http://192.168.1.29:11434"
)
OLLAMA_MODEL = os.environ.get(
    "OLLAMA_MODEL",
    "richardyoung/qwen4-35b-a3b-rebel-think-uncensored:Q5_K_M",
)
# Thinking models burn tokens before content; default off for fiction drafts
OLLAMA_THINK = os.environ.get("OLLAMA_THINK", "0").strip().lower() in (
    "1",
    "true",
    "yes",
    "on",
)
OLLAMA_KEEP_ALIVE = os.environ.get("OLLAMA_KEEP_ALIVE", "30m")
OLLAMA_NUM_BATCH = int(os.environ.get("OLLAMA_NUM_BATCH", "512"))
TTS_BASE_URL = os.environ.get("TTS_BASE_URL", "http://192.168.1.29:8880")
TTS_VOICE = os.environ.get("TTS_VOICE", "af_bella")
TTS_MODEL = os.environ.get("TTS_MODEL", "kokoro")

IDLE_LOCK_MINUTES = int(os.environ.get("IDLE_LOCK_MINUTES", "30"))
IDLE_WARN_MINUTES = int(os.environ.get("IDLE_WARN_MINUTES", "28"))

# Token windows — match OpenWebUI fiction model (num_ctx 32768).
# PIN_NUM_CTX forces one stable window for ALL jobs (avoids 8k↔32k reload thrash).
NUM_CTX_STRUCTURE = int(os.environ.get("NUM_CTX_STRUCTURE", "32768"))
NUM_CTX_DRAFT = int(os.environ.get("NUM_CTX_DRAFT", "32768"))
_pin = os.environ.get("PIN_NUM_CTX", "32768").strip()
PIN_NUM_CTX = int(_pin) if _pin and _pin not in ("0", "false", "off") else 0
RESERVE_STRUCTURE = 2048
RESERVE_DRAFT = 4096
HISTORY_T_DEFAULT = 12
HISTORY_T_CHAPTER = 16
# Outline planning of many chapters needs a long thread for Apply/extract.
HISTORY_T_OUTLINE = 64
# Beat-plan chat → Apply must keep enough thread to fold details into briefs.
HISTORY_T_BEAT_PLAN = 40
METER_WARN = 0.70
METER_CRITICAL = 0.90

# Argon2id — sized for Pi RAM; versioned in vault.kdf_params_json
ARGON2_TIME_COST = 3
ARGON2_MEMORY_COST_KIB = 65536  # 64 MiB
ARGON2_PARALLELISM = 2
ARGON2_HASH_LEN = 32

CRYPTO_VERSION = 1
SCHEMA_VERSION = 2  # segment / beat-first cutover (greenfield wipe)

HOST = os.environ.get("STORY_HOST", "0.0.0.0")
PORT = int(os.environ.get("STORY_PORT", "8765"))


def ensure_data_dirs() -> None:
    STORIES_DIR.mkdir(parents=True, exist_ok=True)
