"""Public condition names accepted by the registry finder."""

from pathlib import Path

from drgood.guardrails import SPECIFIC_DISEASE_EXAMPLE, broad_disease_reason

_ALIASES = {
    "Leptomeningeal metastases": SPECIFIC_DISEASE_EXAMPLE,
    "Type 1 diabetes": "Diabetes Mellitus, Type 1",
    "Type 2 diabetes": "Diabetes Mellitus, Type 2",
    "ALS (amyotrophic lateral sclerosis)": "Amyotrophic Lateral Sclerosis",
    "Triple-negative breast cancer": "Triple Negative Breast Neoplasms",
}
_DESCRIPTORS = Path(__file__).with_name("mesh_conditions_2027.txt").read_text(encoding="utf-8").splitlines()
_PREFERRED_LABELS = {value: label for label, value in _ALIASES.items()}


def _specific(name: str) -> bool:
    lower = name.casefold()
    common = lower.removesuffix(" neoplasms") + " cancer" if lower.endswith(" neoplasms") else lower
    return bool(name) and lower != "diabetes mellitus" and not broad_disease_reason(common)


_NAMES = {
    name for name in [*_DESCRIPTORS, *_ALIASES.values()] if _specific(name)
}
CONDITION_CHOICES = sorted(
    ((_PREFERRED_LABELS.get(name, name), name) for name in _NAMES),
    key=lambda choice: choice[0].casefold(),
)
CONDITION_NAMES = frozenset(_NAMES)
CONDITION_LABELS = {value: label for label, value in CONDITION_CHOICES}
