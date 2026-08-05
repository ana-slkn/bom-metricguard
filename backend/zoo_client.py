from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.zoo.dev"


class ZooClientError(RuntimeError):
    pass


class ZooConversionError(ZooClientError):
    pass


def _get_token() -> str:
    token = os.environ.get("ZOO_API_TOKEN")
    if not token:
        raise ZooClientError(
            "ZOO_API_TOKEN environment variable is not set"
        )
    return token


def _headers(include_content_type: bool = True) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {_get_token()}"}
    if include_content_type:
        headers["Content-Type"] = "application/octet-stream"
    return headers


def _poll_until_complete(
    initial_response: dict[str, Any],
    poll_interval: float = 1.0,
    timeout: float = 180.0,
) -> dict[str, Any]:
    status = initial_response.get("status")

    if status in (None, "completed"):
        return initial_response

    if status == "failed":
        raise ZooClientError(
            f"Zoo API job failed: {initial_response.get('error')}"
        )

    job_id = initial_response.get("id")
    if not job_id:
        raise ZooClientError(
            "Zoo returned an asynchronous status without an operation id"
        )

    deadline = time.monotonic() + timeout
    result = initial_response

    while time.monotonic() < deadline:
        time.sleep(poll_interval)
        response = requests.get(
            f"{BASE_URL}/user/async/operations/{job_id}",
            headers=_headers(include_content_type=False),
            timeout=30,
        )
        response.raise_for_status()
        result = response.json()
        status = result.get("status")

        if status == "completed":
            return result
        if status == "failed":
            raise ZooClientError(
                f"Zoo API job failed: {result.get('error')}"
            )

    raise ZooClientError(
        "Zoo API job did not complete within "
        f"{timeout:.0f} seconds (last status: {status})"
    )


def _post_file_endpoint(
    endpoint: str,
    input_path: Path,
    params: dict[str, Any] | None = None,
    timeout: float = 180.0,
) -> dict[str, Any]:
    response = requests.post(
        f"{BASE_URL}{endpoint}",
        headers=_headers(),
        params=params,
        data=input_path.read_bytes(),
        timeout=timeout,
    )
    response.raise_for_status()
    return _poll_until_complete(response.json(), timeout=timeout)


def _decode_first_output(
    payload: dict[str, Any],
) -> tuple[str, bytes]:
    outputs = payload.get("outputs") or {}

    if not isinstance(outputs, dict):
        raise ZooConversionError(
            f"Unexpected outputs type: {type(outputs).__name__}"
        )
    if not outputs:
        raise ZooConversionError(
            "Zoo conversion returned no output files"
        )

    output_filename, encoded_data = next(iter(outputs.items()))
    if not isinstance(encoded_data, str) or not encoded_data:
        raise ZooConversionError(
            f"Output {output_filename!r} has no base64 contents"
        )

    normalized_data = encoded_data.strip()
    if normalized_data.startswith("data:") and "," in normalized_data:
        normalized_data = normalized_data.split(",", 1)[1]

    missing_padding = (-len(normalized_data)) % 4
    if missing_padding:
        normalized_data += "=" * missing_padding

    try:
        decoded_data = base64.b64decode(
            normalized_data,
            validate=True,
        )
    except Exception as exc:
        raise ZooConversionError(
            f"Output {output_filename!r} is not valid base64: {exc}"
        ) from exc

    return str(output_filename), decoded_data


def convert_cad_file(
    input_path: Path,
    source_format: str,
    target_format: str,
    output_path: Path,
) -> Path:
    payload = _post_file_endpoint(
        endpoint=f"/file/conversion/{source_format}/{target_format}",
        input_path=input_path,
    )
    _, decoded_data = _decode_first_output(payload)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(decoded_data)
    return output_path


def convert_step_to_gltf(
    step_path: Path,
    output_path: Path,
) -> Path:
    return convert_cad_file(
        input_path=step_path,
        source_format="step",
        target_format="gltf",
        output_path=output_path,
    )


def convert_sldprt_to_gltf(
    part_path: Path,
    output_path: Path,
) -> Path:
    return convert_cad_file(
        input_path=part_path,
        source_format="sldprt",
        target_format="gltf",
        output_path=output_path,
    )


def get_file_volume(
    filepath: Path,
    src_format: str,
    output_unit: str = "cm3",
) -> dict[str, Any]:
    return _post_file_endpoint(
        endpoint="/file/volume",
        input_path=filepath,
        params={
            "src_format": src_format,
            "output_unit": output_unit,
        },
    )


def get_file_surface_area(
    filepath: Path,
    src_format: str,
    output_unit: str = "cm2",
) -> dict[str, Any]:
    return _post_file_endpoint(
        endpoint="/file/surface-area",
        input_path=filepath,
        params={
            "src_format": src_format,
            "output_unit": output_unit,
        },
    )


def get_file_center_of_mass(
    filepath: Path,
    src_format: str,
    output_unit: str = "mm",
) -> dict[str, Any]:
    return _post_file_endpoint(
        endpoint="/file/center-of-mass",
        input_path=filepath,
        params={
            "src_format": src_format,
            "output_unit": output_unit,
        },
    )


def get_file_mass(
    filepath: Path,
    src_format: str,
    material_density: float,
    material_density_unit: str = "kg:m3",
    output_unit: str = "kg",
) -> dict[str, Any]:
    return _post_file_endpoint(
        endpoint="/file/mass",
        input_path=filepath,
        params={
            "src_format": src_format,
            "material_density": material_density,
            "material_density_unit": material_density_unit,
            "output_unit": output_unit,
        },
    )