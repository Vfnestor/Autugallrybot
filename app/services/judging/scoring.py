import math
from dataclasses import dataclass


@dataclass(frozen=True)
class Criterion:
    key: str
    label: str
    description: str


CRITERIA = (
    Criterion(
        "composition",
        "ترکیب‌بندی",
        "framing, balance, leading lines, use of space, subject placement",
    ),
    Criterion(
        "lighting",
        "نورپردازی",
        "quality, direction and mood of light, handling of shadows and highlights",
    ),
    Criterion(
        "exposure",
        "نوردهی",
        "correct or deliberately chosen exposure, dynamic range, no unintended clipping",
    ),
    Criterion(
        "focus",
        "فوکوس و وضوح",
        "sharpness where it matters, depth of field, absence of unwanted blur",
    ),
    Criterion(
        "color",
        "رنگ و هارمونی رنگی",
        "color harmony, palette, white balance, tonal treatment",
    ),
    Criterion(
        "creativity",
        "خلاقیت و اصالت",
        "originality, fresh viewpoint, non-cliche idea",
    ),
    Criterion(
        "narrative",
        "روایت بصری",
        "story, emotion and meaning conveyed by the image",
    ),
    Criterion(
        "technical",
        "کیفیت فنی",
        "noise, artifacts, processing quality, overall technical finish",
    ),
    Criterion(
        "perspective",
        "زاویه دید و پرسپکتیو",
        "choice of viewpoint, perspective, lens effect",
    ),
    Criterion(
        "theme_relevance",
        "ارتباط با موضوع",
        "how well the photograph fits the contest theme",
    ),
)

CRITERIA_KEYS = tuple(criterion.key for criterion in CRITERIA)

DEFAULT_WEIGHTS = {
    "composition": 12,
    "lighting": 10,
    "exposure": 8,
    "focus": 8,
    "color": 10,
    "creativity": 14,
    "narrative": 10,
    "technical": 8,
    "perspective": 6,
    "theme_relevance": 14,
}

# system_settings key holding the weights as a JSON object.
SETTINGS_KEY = "judging_weights"


def normalize_weights(raw):
    """Validate a weights mapping; raises ValueError when invalid."""
    if not isinstance(raw, dict):
        raise ValueError("وزن‌ها باید یک شیء (object) باشند.")

    weights = {}
    for key in CRITERIA_KEYS:
        value = raw.get(key)
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError(f"وزن «{key}» معتبر نیست.")
        weights[key] = float(value)

    if sum(weights.values()) <= 0:
        raise ValueError("جمع وزن‌ها باید مثبت باشد.")
    return weights


def compute_final_score(scores, weights):
    """Weighted average of the criteria scores, 0-100, rounded to 2 decimals."""
    total_weight = sum(weights[key] for key in CRITERIA_KEYS)
    weighted = sum(scores[key] * weights[key] for key in CRITERIA_KEYS)
    return round(weighted / total_weight, 2)