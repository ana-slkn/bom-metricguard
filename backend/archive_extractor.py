from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ExtractedProject:
    root: Path
    parts: list[Path]
    assemblies: list[Path]


def find_7zip() -> str:
    candidates = [
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    ]

    for path in candidates:
        if path.is_file():
            return str(path)

    raise RuntimeError(
        "7-Zip was not found. Checked:\n"
        + "\n".join(str(path) for path in candidates)
    )


def extract_rar(
    archive: Path,
    output_dir: Path,
) -> ExtractedProject:
    archive = archive.resolve()
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    result = subprocess.run(
        [
            find_7zip(),
            "x",
            str(archive),
            f"-o{output_dir}",
            "-y",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )

    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)

    parts = sorted(
        path
        for path in output_dir.rglob("*")
        if path.is_file()
        and path.suffix.casefold() == ".sldprt"
        and not path.name.startswith("~$")
    )

    assemblies = sorted(
        path
        for path in output_dir.rglob("*")
        if path.is_file()
        and path.suffix.casefold() == ".sldasm"
        and not path.name.startswith("~$")
    )

    return ExtractedProject(
        root=output_dir,
        parts=parts,
        assemblies=assemblies,
    )


def normalize_cad_name(value: str) -> str:
    stem = Path(value).stem.casefold()
    stem = re.sub(r"[^a-zа-яё0-9]+", " ", stem)
    return " ".join(stem.split())


def find_solidworks_part(
    project: ExtractedProject,
    requested_name: str,
) -> Path:
    requested_key = normalize_cad_name(requested_name)

    exact_matches = [
        path
        for path in project.parts
        if normalize_cad_name(path.name) == requested_key
    ]

    if len(exact_matches) == 1:
        return exact_matches[0]
    if len(exact_matches) > 1:
        raise RuntimeError(
            f"Multiple SLDPRT files match {requested_name!r}: "
            + ", ".join(path.name for path in exact_matches)
        )

    fuzzy_matches = [
        path
        for path in project.parts
        if requested_key in normalize_cad_name(path.name)
        or normalize_cad_name(path.name) in requested_key
    ]

    if len(fuzzy_matches) == 1:
        return fuzzy_matches[0]
    if not fuzzy_matches:
        raise FileNotFoundError(
            f"No SLDPRT file matching {requested_name!r} "
            "was found in the archive"
        )

    raise RuntimeError(
        f"Ambiguous SLDPRT match for {requested_name!r}: "
        + ", ".join(path.name for path in fuzzy_matches)
    )