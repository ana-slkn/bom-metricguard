"""
step_parser.py

Lightweight STEP (ISO-10303-21) parser — extracts:
- the declared length unit (e.g. MILLI/METRE, or INCH) from the file header
- the list of named parts (PRODUCT entries), with Cyrillic/unicode escapes decoded

This does NOT do full STEP parsing (no geometry). It's a pragmatic text-based
extraction good enough for a "what units / what parts does this file claim"
check, which is what BOM-MetricGuard needs.
"""

import re
from dataclasses import dataclass, field


def detect_length_unit(text: str) -> str:
    upper = text.upper()

    # Conversion-based units must be checked first.
    if re.search(
        r"CONVERSION_BASED_UNIT\s*\(\s*['\"]INCH['\"]",
        upper,
    ):
        return "INCH"

    if re.search(
        r"CONVERSION_BASED_UNIT\s*\(\s*['\"]FOOT['\"]",
        upper,
    ):
        return "FOOT"

    if re.search(
        r"CONVERSION_BASED_UNIT\s*\(\s*['\"]MILLIMETRE['\"]",
        upper,
    ):
        return "MILLI.METRE"

    # SI units after conversion-based units.
    if re.search(
        r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.\s*\)",
        upper,
    ):
        return "MILLI.METRE"

    if re.search(
        r"SI_UNIT\s*\(\s*\$\s*,\s*\.METRE\.\s*\)",
        upper,
    ):
        return "METRE"

    return "UNKNOWN"


@dataclass
class StepFileInfo:
    filename: str
    length_unit: str | None      # e.g. "MILLI.METRE", "INCH", "METRE"
    part_names: list[str] = field(default_factory=list)
    raw_unit_lines: list[str] = field(default_factory=list)


def _decode_x2_escapes(s: str) -> str:
    """Decode STEP's \\X2\\....\\X0\\ unicode escape sequences (used for non-ASCII names)."""
    def repl(m: re.Match) -> str:
        hexstr = m.group(1)
        chars = [hexstr[i:i + 4] for i in range(0, len(hexstr), 4)]
        return "".join(chr(int(c, 16)) for c in chars)
    return re.sub(r"\\X2\\(.*?)\\X0\\", repl, s)


def parse_step_file(path: str) -> StepFileInfo:
    with open(path, encoding="latin1") as f:
        content = f.read()

    # --- Units ---
    unit_matches = re.findall(
        r"LENGTH_UNIT\s*\(\s*\)\s*"
        r"NAMED_UNIT\s*\(\s*\*\s*\)\s*"
        r"SI_UNIT\s*\(\s*([^)]*)\)",
        content,
        flags=re.IGNORECASE,
    )

    raw_unit_lines = [unit.strip() for unit in unit_matches]

    # Important: detect conversion-based units first.
    # An INCH definition also contains a METRE reference because
    # 1 inch is defined as 0.0254 metre.
    length_unit = detect_length_unit(content)

    # --- Part names ---
    raw_names = re.findall(
        r"PRODUCT\s*\(\s*'([^']*)'",
        content,
        flags=re.IGNORECASE,
    )

    part_names = [_decode_x2_escapes(name) for name in raw_names]

    return StepFileInfo(
        filename=path,
        length_unit=length_unit,
        part_names=part_names,
        raw_unit_lines=raw_unit_lines,
    )

if __name__ == "__main__":
    import sys

    for filepath in sys.argv[1:]:
        info = parse_step_file(filepath)
        print(f"=== {info.filename} ===")
        print(f"Declared length unit: {info.length_unit}")
        print(f"Parts found: {len(info.part_names)}")
        for name in info.part_names:
            print(f"  - {name}")
        print()
