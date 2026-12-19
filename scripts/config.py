import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
ENUMS = json.loads((ROOT / "web/shared/enums.json").read_text(encoding="utf-8"))
DOMESTIC_FIELDS = ("presentation", "manuscript", "registration")
DOMESTIC_LABELS = dict(zip(DOMESTIC_FIELDS, ("発表申込", "原稿提出", "参加登録")))
REPOSITORY = os.getenv("GITHUB_REPOSITORY", "t-yokoga/cfp")
SECTION_MAX_CHARS = int(os.getenv("SECTION_MAX_CHARS", "20000"))
LLM_MAX_INPUT_CHARS = int(os.getenv("LLM_MAX_INPUT_CHARS", "12000"))
LLM_MAX_CALLS = int(os.getenv("LLM_MAX_CALLS", "20"))
LLM_PROVIDERS = tuple(
    name.strip() for name in os.getenv("LLM_PROVIDERS", "gemini").split(",")
    if name.strip()
)
