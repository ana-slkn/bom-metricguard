from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from backend.archive_extractor import extract_rar
from backend.step_parser import parse_step_file

from backend.duplicate_checker import (
    extract_occurrence_names,
    find_consecutive_duplicates,
)

from backend.material_checker import check_materials

from backend.openswx_reader import (
    OpenSwxError,
    inspect_solidworks_part,
)

def normalize_linear_unit(unit: str | None) -> str | None:
    if not unit:
        return None

    normalized = unit.strip().upper().replace(" ", "")

    if "MILLI" in normalized and (
        "METRE" in normalized or "METER" in normalized
    ):
        return "mm"

    if normalized in {
        "MM",
        "MILLIMETRE",
        "MILLIMETER",
    }:
        return "mm"

    if "INCH" in normalized:
        return "inch"

    if normalized in {
        "METRE",
        "METER",
        "M",
    }:
        return "m"

    if "CENTI" in normalized and (
        "METRE" in normalized or "METER" in normalized
    ):
        return "cm"

    return None


def native_part_exists_in_step(
    native_key: str,
    step_names: set[str],
) -> bool:
    return any(
        native_key == step_name
        or native_key in step_name
        or step_name in native_key
        for step_name in step_names
    )
def audit_project(rar_path: Path, step_path: Path, part_step_paths: list[Path], materials_csv_path: Path | None = None) -> dict:
    with tempfile.TemporaryDirectory(prefix="metricguard_") as temp_dir:
        project = extract_rar(
            archive=rar_path,
            output_dir=Path(temp_dir),
        )

        step_result = parse_step_file(step_path)
        occurrence_names = extract_occurrence_names(step_path)

        duplicate_findings = find_consecutive_duplicates(
            occurrence_names=occurrence_names,
            threshold=3,
        )

        findings = []

        native_parts_analysis = []

        for native_part_path in project.parts:
            try:
                native_part_info = inspect_solidworks_part(
                    native_part_path
                )
                native_parts_analysis.append(native_part_info)
        
            except OpenSwxError as exc:
                findings.append(
                    {
                        "type": "native_solidworks_part_skipped",
                        "severity": "info",
                        "part": native_part_path.name,
                        "message": (
                            f"Native SolidWorks analysis was skipped for "
                            f"{native_part_path.name}: {exc}"
                        ),
                    }
                )

        assembly_linear_unit = normalize_linear_unit(
            step_result.length_unit
        )

        for native_part in native_parts_analysis:
            if native_part.material_missing:
                findings.append(
                    {
                        "type": "missing_material",
                        "severity": "warning",
                        "part": native_part.filename,
                        "source": "native_sldprt",
                        "message": (
                            f"{native_part.filename} has no assigned "
                            "material in its native SolidWorks file."
                        ),
                    }
                )

            if (
                assembly_linear_unit is not None
                and native_part.linear_unit is not None
                and native_part.linear_unit
                != assembly_linear_unit
            ):
                findings.append(
                    {
                        "type": (
                            "part_unit_differs_from_assembly"
                        ),
                        "severity": "critical",
                        "part": native_part.filename,
                        "part_unit_system": (
                            native_part.unit_system
                        ),
                        "part_linear_unit": (
                            native_part.linear_unit
                        ),
                        "assembly_unit": (
                            assembly_linear_unit
                        ),
                        "source": "native_sldprt",
                        "message": (
                            f"{native_part.filename} uses "
                            f"{native_part.linear_unit} "
                            f"({native_part.unit_system}), while "
                            f"the assembly STEP uses "
                            f"{assembly_linear_unit}."
                        ),
                    }
                )

        native_part_names = {
            part.stem.casefold(): part.name
            for part in project.parts
        }

        step_part_names = {
            name.casefold()
            for name in step_result.part_names
        }

        part_step_analysis = []

        for part_step_path in part_step_paths:
            part_info = parse_step_file(part_step_path)

            part_step_analysis.append(
                {
                    "filename": part_step_path.name,
                    "declared_unit": part_info.length_unit,
                }
            )

            if part_info.length_unit != step_result.length_unit:
                findings.append(
                    {
                        "type": "part_unit_differs_from_assembly",
                        "severity": "critical",
                        "part": part_step_path.stem,
                        "part_unit": part_info.length_unit,
                        "assembly_unit": step_result.length_unit,
                        "message": (
                            f"{part_step_path.name} uses "
                            f"{part_info.length_unit}, while the merged "
                            f"assembly STEP uses {step_result.length_unit}. "
                            "The assembly export normalized the original "
                            "unit difference."
                        ),
                    }
                )

        for native_key, native_filename in native_part_names.items():
            if not native_part_exists_in_step(
                native_key=native_key,
                step_names=step_part_names,
            ):
                findings.append(
                        {
                            "type": "unmatched_native_filename",
                            "severity": "info",
                            "part": native_filename,
                            "message": (
                                "No direct filename match was found in the STEP product names. "
                                "This may be caused by Toolbox aliases or renamed components."
                            ),
                        }
                )
        if materials_csv_path is not None:
            material_findings = check_materials(
                csv_path=materials_csv_path,
                native_parts=project.parts,
            )

            findings.extend(material_findings)
        findings.extend(duplicate_findings)

        summary = {
            "critical": sum(
                finding["severity"] == "critical"
                for finding in findings
            ),
            "warnings": sum(
                finding["severity"] == "warning"
                for finding in findings
            ),
            "info": sum(
                finding["severity"] == "info"
                for finding in findings
            ),
        }
        return {
            "inputs": {
                "rar": rar_path.name,
                "step": step_path.name,
            },
            "native_project": {
                "parts_count": len(project.parts),
                "assemblies_count": len(project.assemblies),
                "parts": [part.name for part in project.parts],
                "assemblies": [
                    assembly.name for assembly in project.assemblies
                ],
            },
            "step_analysis": {
            "declared_unit": step_result.length_unit,
            "part_names": step_result.part_names,
            "raw_unit_lines_count": len(step_result.raw_unit_lines),
            "occurrence_count": len(occurrence_names),
        },             
            "native_solidworks_analysis": [
                part.to_dict()
                for part in native_parts_analysis
            ],
            "part_step_analysis": part_step_analysis,
            "findings": findings,
            "summary": summary,
        }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit a CAD project using RAR + STEP"
    )

    parser.add_argument("--rar", required=True, type=Path)
    parser.add_argument("--step", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--part-steps", type=Path, nargs="*", default=[])
    parser.add_argument(
        "--materials-csv",
        type=Path,
        default=None,
    )


    args = parser.parse_args()

    report = audit_project(
        rar_path=args.rar,
        step_path=args.step,
        part_step_paths=args.part_steps,
        materials_csv_path=args.materials_csv,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)

    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()