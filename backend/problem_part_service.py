from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from backend.archive_extractor import (
    extract_rar,
    find_solidworks_part,
)
from backend.zoo_client import (
    convert_sldprt_to_gltf,
    get_file_volume,
)


@dataclass
class ProblemPartInspection:
    requested_part: str
    source_filename: str
    model_bytes: bytes
    volume_response: dict[str, Any]
    volume_unit: str

    def to_session_dict(self) -> dict[str, Any]:
        return {
            "requested_part": self.requested_part,
            "source_filename": self.source_filename,
            "model_bytes": self.model_bytes,
            "volume_response": self.volume_response,
            "volume_unit": self.volume_unit,
        }


def inspect_problem_part(
    archive_path: Path,
    requested_part: str,
    volume_unit: str = "cm3",
) -> ProblemPartInspection:
    with tempfile.TemporaryDirectory(
        prefix="metricguard_problem_part_"
    ) as temp_dir:
        root = Path(temp_dir)
        project = extract_rar(
            archive=archive_path,
            output_dir=root / "extracted",
        )

        source_part = find_solidworks_part(
            project=project,
            requested_name=requested_part,
        )

        gltf_path = root / f"{source_part.stem}.gltf"

        convert_sldprt_to_gltf(
            part_path=source_part,
            output_path=gltf_path,
        )

        volume_response = get_file_volume(
            filepath=source_part,
            src_format="sldprt",
            output_unit=volume_unit,
        )

        return ProblemPartInspection(
            requested_part=requested_part,
            source_filename=source_part.name,
            model_bytes=gltf_path.read_bytes(),
            volume_response=volume_response,
            volume_unit=volume_unit,
        )
