from __future__ import annotations

import json
import struct
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path, PureWindowsPath
from typing import Any


SWX_DUMP_WSL = "/home/ana/openswx/build/asmbox/swx_dump"
CONFIG_DUMP_WSL = "/tmp/openswx-stream-Contents_Config-0.bin"

MISSING_MATERIAL_VALUES = {
    "",
    "-",
    "- нет -",
    "материал <не указан>",
    "material <not specified>",
    "not specified",
}

BINARY_UNIT_SYSTEMS = {
    0: "CGS",
    1: "MKS",
    2: "IPS",
    3: "CUSTOM",
    4: "MMGS",
}

SYSTEM_LINEAR_UNITS = {
    "CGS": "cm",
    "MKS": "m",
    "IPS": "inch",
    "MMGS": "mm",
    "CUSTOM": None,
}


class OpenSwxError(RuntimeError):
    pass


@dataclass
class NativePartInfo:
    path: str
    filename: str
    configurations: list[str]
    materials: list[str | None]
    material_missing: bool
    unit_system: str | None
    linear_unit: str | None
    unit_source: str | None
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def windows_to_wsl_path(path: Path) -> str:
    resolved = path.resolve()
    windows_path = PureWindowsPath(str(resolved))

    drive = windows_path.drive.rstrip(":").lower()
    if not drive:
        raise OpenSwxError(f"Path has no Windows drive: {path}")

    relative_parts = windows_path.parts[1:]
    return "/mnt/" + drive + "/" + "/".join(relative_parts)


def _run_wsl(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    process = subprocess.run(
        ["wsl.exe", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )

    if process.returncode != 0:
        message = process.stderr.strip() or process.stdout.strip()
        raise OpenSwxError(message or "WSL command failed")

    return process


def _read_binary_unit_system() -> tuple[str | None, str | None]:
    process = _run_wsl(
        [
            "python3",
            "-c",
            (
                "from pathlib import Path; "
                f"p=Path('{CONFIG_DUMP_WSL}'); "
                "print(p.read_bytes().hex() if p.exists() else '')"
            ),
        ]
    )

    hex_data = process.stdout.strip()
    if not hex_data:
        return None, None

    try:
        data = bytes.fromhex(hex_data)
    except ValueError as exc:
        raise OpenSwxError(
            "Invalid Config-0 hex returned by WSL"
        ) from exc

    object_name = b"moUnitSysUnits_c"
    position = data.find(object_name)

    if position < 0:
        return None, None

    next_object = data.find(
        b"\xff\xff\x01\x00",
        position + len(object_name),
    )

    if next_object < 2:
        return None, None

    raw_value = struct.unpack_from(
        "<H",
        data,
        next_object - 2,
    )[0]

    return (
        BINARY_UNIT_SYSTEMS.get(raw_value),
        f"binary:{raw_value}",
    )


def _extract_materials(
    configurations: list[dict[str, Any]],
) -> tuple[list[str | None], bool]:
    materials: list[str | None] = []

    for configuration in configurations:
        properties = configuration.get("properties") or {}

        value = properties.get("Материал")
        if value is None:
            value = properties.get("Material")

        normalized = str(value or "").strip()
        materials.append(normalized or None)

    if not materials:
        return [], True

    missing = any(
        (material or "").strip().casefold()
        in MISSING_MATERIAL_VALUES
        for material in materials
    )

    return materials, missing


def inspect_solidworks_part(path: Path) -> NativePartInfo:
    path = path.resolve()

    if not path.is_file():
        raise OpenSwxError(
            f"SLDPRT file does not exist: {path}"
        )

    wsl_path = windows_to_wsl_path(path)

    _run_wsl(["rm", "-f", CONFIG_DUMP_WSL])

    process = _run_wsl(
        [SWX_DUMP_WSL, wsl_path]
    )

    try:
        payload = json.loads(process.stdout)
    except json.JSONDecodeError as exc:
        raise OpenSwxError(
            f"swx_dump returned invalid JSON for "
            f"{path.name}: {exc}"
        ) from exc

    configurations = payload.get("configurations") or []

    names = [
        str(
            configuration.get("name")
            or f"Config-{index}"
        )
        for index, configuration in enumerate(
            configurations
        )
    ]

    materials, material_missing = _extract_materials(
        configurations
    )

    unit_system, unit_source = (
        _read_binary_unit_system()
    )

    linear_unit = SYSTEM_LINEAR_UNITS.get(
        unit_system
    )

    warnings: list[str] = []

    if unit_system == "CUSTOM":
        warnings.append(
            "Custom unit system detected; exact "
            "linear unit is not decoded."
        )
    elif unit_system is None:
        warnings.append(
            "Native unit system could not be determined."
        )

    return NativePartInfo(
        path=str(path),
        filename=path.name,
        configurations=names,
        materials=materials,
        material_missing=material_missing,
        unit_system=unit_system,
        linear_unit=linear_unit,
        unit_source=unit_source,
        warnings=warnings,
    )


def inspect_solidworks_parts(
    paths: list[Path],
) -> list[NativePartInfo]:
    results: list[NativePartInfo] = []

    for path in paths:
        results.append(
            inspect_solidworks_part(path)
        )

    return results
