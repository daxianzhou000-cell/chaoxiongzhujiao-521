import re


SUPERSCRIPT_UNICODE_MAP = {
    "\u2070": "0",
    "\u00b9": "1",
    "\u00b2": "2",
    "\u00b3": "3",
    "\u2074": "4",
    "\u2075": "5",
    "\u2076": "6",
    "\u2077": "7",
    "\u2078": "8",
    "\u2079": "9",
    "\u207a": "+",
    "\u207b": "-",
    "\u207c": "=",
    "\u207d": "(",
    "\u207e": ")",
    "\u207f": "n",
    "\u2071": "i",
}

SUBSCRIPT_UNICODE_MAP = {
    "\u2080": "0",
    "\u2081": "1",
    "\u2082": "2",
    "\u2083": "3",
    "\u2084": "4",
    "\u2085": "5",
    "\u2086": "6",
    "\u2087": "7",
    "\u2088": "8",
    "\u2089": "9",
    "\u208a": "+",
    "\u208b": "-",
    "\u208c": "=",
    "\u208d": "(",
    "\u208e": ")",
    "\u2090": "a",
    "\u2091": "e",
    "\u2092": "o",
    "\u2093": "x",
    "\u2095": "h",
    "\u2096": "k",
    "\u2097": "l",
    "\u2098": "m",
    "\u2099": "n",
    "\u209a": "p",
    "\u209b": "s",
    "\u209c": "t",
}

DISPLAY_SUPERSCRIPT_MAP = {
    "0": "\u2070",
    "1": "\u00b9",
    "2": "\u00b2",
    "3": "\u00b3",
    "4": "\u2074",
    "5": "\u2075",
    "6": "\u2076",
    "7": "\u2077",
    "8": "\u2078",
    "9": "\u2079",
    "+": "\u207a",
    "-": "\u207b",
    "=": "\u207c",
    "(": "\u207d",
    ")": "\u207e",
    "n": "\u207f",
    "i": "\u2071",
}

DISPLAY_SUBSCRIPT_MAP = {
    "0": "\u2080",
    "1": "\u2081",
    "2": "\u2082",
    "3": "\u2083",
    "4": "\u2084",
    "5": "\u2085",
    "6": "\u2086",
    "7": "\u2087",
    "8": "\u2088",
    "9": "\u2089",
    "+": "\u208a",
    "-": "\u208b",
    "=": "\u208c",
    "(": "\u208d",
    ")": "\u208e",
    "a": "\u2090",
    "e": "\u2091",
    "o": "\u2092",
    "x": "\u2093",
    "h": "\u2095",
    "k": "\u2096",
    "l": "\u2097",
    "m": "\u2098",
    "n": "\u2099",
    "p": "\u209a",
    "s": "\u209b",
    "t": "\u209c",
}

MATH_SYMBOL_NORMALIZATION = {
    "\u00d7": "\u00d7",
    "\u00f7": "\u00f7",
    "\u2264": "\u2264",
    "\u2265": "\u2265",
    "\u2248": "\u2248",
    "\u03c0": "\u03c0",
    "\u2212": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\uff0d": "-",
}

SCRIPTED_BASE_PATTERN = re.compile(
    r"(?P<base>[A-Za-z\u03c0\)])(?P<exp>[23])(?=(?:[A-Za-z\u03c0\(\)\+\-\*/=,\.\uff0c\uff0e\u3002\u3001\u2264\u2265\u00d7\u00f7\s]|$))"
)


def convert_inline_unicode_scripts(text):
    converted = []
    for char in text:
        if char in SUPERSCRIPT_UNICODE_MAP:
            converted.append(f"^{SUPERSCRIPT_UNICODE_MAP[char]}")
        elif char in SUBSCRIPT_UNICODE_MAP:
            converted.append(f"_{SUBSCRIPT_UNICODE_MAP[char]}")
        else:
            converted.append(char)
    return "".join(converted)


def _apply_symbol_normalization(text):
    normalized = text or ""
    for source, target in MATH_SYMBOL_NORMALIZATION.items():
        normalized = normalized.replace(source, target)
    return normalized


def _normalize_roots(text):
    normalized = text
    normalized = re.sub(r"(?:sqrt|Sqrt)\s*\(", "\u221a(", normalized)
    normalized = re.sub(r"\u6839\u53f7\s*\(", "\u221a(", normalized)
    normalized = re.sub(r"\u221a\s*\(", "\u221a(", normalized)
    normalized = re.sub(r"\u221a\s*([A-Za-z0-9]+)", lambda match: "\u221a" + match.group(1), normalized)
    return normalized


def _replace_superscript_token(token):
    return "".join(DISPLAY_SUPERSCRIPT_MAP.get(char, f"^{char}") for char in token)


def _replace_subscript_token(token):
    return "".join(DISPLAY_SUBSCRIPT_MAP.get(char, f"_{char}") for char in token)


def normalize_math_text(text):
    if not text:
        return ""

    normalized = convert_inline_unicode_scripts(text)
    normalized = _apply_symbol_normalization(normalized)
    normalized = _normalize_roots(normalized)
    normalized = re.sub(r"\^\(([^)]+)\)", lambda match: _replace_superscript_token(match.group(1)), normalized)
    normalized = re.sub(r"_\(([^)]+)\)", lambda match: _replace_subscript_token(match.group(1)), normalized)
    normalized = re.sub(r"\^([0-9ni+\-=()])", lambda match: _replace_superscript_token(match.group(1)), normalized)
    normalized = re.sub(r"_([0-9a-z+\-=()])", lambda match: _replace_subscript_token(match.group(1)), normalized)
    normalized = SCRIPTED_BASE_PATTERN.sub(lambda match: f"{match.group('base')}{DISPLAY_SUPERSCRIPT_MAP[match.group('exp')]}", normalized)
    normalized = re.sub(r"\s{2,}", " ", normalized)
    return normalized.strip()
