from __future__ import annotations

import re
from pathlib import Path


ENTITY_RE = re.compile(
    r"#(\d+)\s*=\s*(.*?)\s*;",
    flags=re.DOTALL,
)


def decode_x2_escapes(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        hex_text = match.group(1)

        chunks = [
            hex_text[index:index + 4]
            for index in range(0, len(hex_text), 4)
        ]

        return "".join(
            chr(int(chunk, 16))
            for chunk in chunks
        )

    return re.sub(
        r"\\X2\\(.*?)\\X0\\",
        replace,
        value,
    )


def parse_entities(content: str) -> dict[int, str]:
    return {
        int(entity_id): body.strip()
        for entity_id, body in ENTITY_RE.findall(content)
    }


def extract_references(entity_body: str) -> list[int]:
    return [
        int(reference)
        for reference in re.findall(r"#(\d+)", entity_body)
    ]


def extract_product_name(entity_body: str) -> str | None:
    match = re.search(
        r"PRODUCT\s*\(\s*'([^']*)'",
        entity_body,
        flags=re.IGNORECASE | re.DOTALL,
    )

    if not match:
        return None

    return decode_x2_escapes(match.group(1)).strip()


def resolve_product_name(
    start_entity_id: int,
    entities: dict[int, str],
    max_depth: int = 12,
) -> str | None:
    """
    Follow STEP references from PRODUCT_DEFINITION to PRODUCT.

    Uses breadth-first search because exporter reference chains vary.
    """
    queue: list[tuple[int, int]] = [(start_entity_id, 0)]
    visited: set[int] = set()

    while queue:
        entity_id, depth = queue.pop(0)

        if entity_id in visited:
            continue

        visited.add(entity_id)

        if depth > max_depth:
            continue

        body = entities.get(entity_id)

        if body is None:
            continue

        product_name = extract_product_name(body)

        if product_name:
            return product_name

        for reference_id in extract_references(body):
            if reference_id not in visited:
                queue.append((reference_id, depth + 1))

    return None


def extract_occurrence_names(step_path: Path) -> list[str]:
    content = step_path.read_text(
        encoding="latin1",
        errors="replace",
    )

    entities = parse_entities(content)
    occurrence_names: list[str] = []

    for entity_id, body in entities.items():
        if not body.upper().startswith(
            "NEXT_ASSEMBLY_USAGE_OCCURRENCE"
        ):
            continue

        references = extract_references(body)

        # Expected NAUO references:
        # parent PRODUCT_DEFINITION, child PRODUCT_DEFINITION
        if len(references) < 2:
            continue

        child_product_definition_id = references[-1]

        product_name = resolve_product_name(
            start_entity_id=child_product_definition_id,
            entities=entities,
        )

        if product_name:
            occurrence_names.append(product_name)
        else:
            occurrence_names.append(
                f"UNRESOLVED_#{child_product_definition_id}"
            )

    return occurrence_names


def normalize_occurrence_name(name: str) -> str:
    normalized = name.strip()

    # Remove common instance suffixes if present.
    normalized = re.sub(
        r"(?:[-_<]\d+>?)+$",
        "",
        normalized,
    )

    return normalized.casefold()


def make_duplicate_finding(
    name: str,
    count: int,
) -> dict:
    clean_name = re.sub(
        r"(?:[-_<]\d+>?)+$",
        "",
        name.strip(),
    )

    return {
        "type": "suspicious_duplicate_run",
        "severity": "warning",
        "part": clean_name,
        "count": count,
        "message": (
            f"{clean_name} appears {count} times consecutively "
            "in the assembly occurrence list."
        ),
    }


def find_consecutive_duplicates(
    occurrence_names: list[str],
    threshold: int = 3,
) -> list[dict]:
    if not occurrence_names:
        return []

    findings: list[dict] = []

    current_name = occurrence_names[0]
    current_normalized = normalize_occurrence_name(current_name)
    current_count = 1

    for name in occurrence_names[1:]:
        normalized = normalize_occurrence_name(name)

        if normalized == current_normalized:
            current_count += 1
            continue

        if current_count >= threshold:
            findings.append(
                make_duplicate_finding(
                    name=current_name,
                    count=current_count,
                )
            )

        current_name = name
        current_normalized = normalized
        current_count = 1

    if current_count >= threshold:
        findings.append(
            make_duplicate_finding(
                name=current_name,
                count=current_count,
            )
        )

    return findings