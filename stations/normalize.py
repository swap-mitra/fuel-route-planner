"""City name normalisation shared by the importers and request-time geocoding."""

import re
import unicodedata

# Abbreviations as they appear in the price CSV, expanded to the gazetteer's spelling.
_ABBREVIATIONS = {"ST": "SAINT", "STE": "SAINTE", "FT": "FORT", "MT": "MOUNT", "PT": "PORT"}

# Gazetteer names end in a lowercase legal description ("Abbeville city", "Abanda CDP",
# "Nashville-Davidson metropolitan government (balance)").
_GAZETTEER_SUFFIX = re.compile(r"(\s+(\([a-z ]+\)|[a-z]+|CDP))+$")


def city_key(name: str) -> str:
    """Return a comparison key: ASCII, upper case, abbreviations expanded, no spaces or
    punctuation. "St. Louis" and "SAINT LOUIS" both give "SAINTLOUIS"; "Mc Lean" and
    "McLean" both give "MCLEAN"."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^A-Z0-9]+", " ", ascii_name.upper()).split()
    return "".join(_ABBREVIATIONS.get(w, w) for w in words)


def gazetteer_place_name(name: str) -> str:
    """Strip the Census legal description: "Abbeville city" -> "Abbeville"."""
    return _GAZETTEER_SUFFIX.sub("", name)
