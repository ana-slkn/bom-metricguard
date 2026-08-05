from __future__ import annotations

import csv
from pathlib import Path


def check_materials(
    csv_path: Path,
    native_parts: list[Path],
) -> list[dict]:
    findings: list[dict] = []

    native_names = {
        part.name.casefold(): part.name
        for part in native_parts
    }

    with csv_path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        reader = csv.DictReader(file)

        required_columns = {"filename", "material"}

        if not reader.fieldnames:
            raise ValueError("Material CSV has no header")

        missing_columns = required_columns - set(reader.fieldnames)

        if missing_columns:
            raise ValueError(
                f"Material CSV is missing columns: "
                f"{', '.join(sorted(missing_columns))}"
            )

        for row in reader:
            filename = (row.get("filename") or "").strip()
            material = (row.get("material") or "").strip()

            if not filename:
                continue

            normalized_name = filename.casefold()

            if normalized_name not in native_names:
                findings.append(
                    {
                        "type": "material_part_not_found",
                        "severity": "info",
                        "part": filename,
                        "message": (
                            "The part listed in material metadata "
                            "was not found in the native archive."
                        ),
                    }
                )
                continue

            if not material:
                findings.append(
                    {
                        "type": "missing_material",
                        "severity": "critical",
                        "part": native_names[normalized_name],
                        "message": (
                            "No material is assigned in the native "
                            "SolidWorks metadata."
                        ),
                    }
                )

    return findings