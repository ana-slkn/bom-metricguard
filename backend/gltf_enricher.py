from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping


class GltfEnrichmentError(RuntimeError):
    """Raised when a glTF file cannot be enriched safely."""


@dataclass(frozen=True)
class ComponentNode:
    node_index: int
    child_position: int
    mesh_count: int
    child_count: int
    original_name: str | None


def normalize_cad_name(value: str) -> str:
    """Normalize CAD filenames and component names for comparison."""
    value = Path(str(value)).stem.casefold()
    value = re.sub(r"[^a-zа-яё0-9]+", " ", value)
    return " ".join(value.split())


def _read_gltf(gltf_path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(gltf_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise GltfEnrichmentError(
            f"glTF file does not exist: {gltf_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise GltfEnrichmentError(
            f"Invalid JSON glTF file: {gltf_path}"
        ) from exc

    if not isinstance(payload, dict):
        raise GltfEnrichmentError(
            "The glTF root must be a JSON object."
        )

    nodes = payload.get("nodes")
    scenes = payload.get("scenes")

    if not isinstance(nodes, list) or not nodes:
        raise GltfEnrichmentError(
            "The glTF does not contain any nodes."
        )

    if not isinstance(scenes, list) or not scenes:
        raise GltfEnrichmentError(
            "The glTF does not contain any scenes."
        )

    return payload


def _active_scene_root_indices(gltf: Mapping[str, Any]) -> list[int]:
    scenes = gltf["scenes"]
    scene_index = gltf.get("scene", 0)

    if not isinstance(scene_index, int):
        scene_index = 0

    if scene_index < 0 or scene_index >= len(scenes):
        raise GltfEnrichmentError(
            f"Invalid active scene index: {scene_index}."
        )

    root_indices = scenes[scene_index].get("nodes", [])

    if not isinstance(root_indices, list) or not root_indices:
        raise GltfEnrichmentError(
            "The active glTF scene has no root nodes."
        )

    return [
        index
        for index in root_indices
        if isinstance(index, int)
    ]


def _find_component_parent_index(
    gltf: Mapping[str, Any],
) -> int:
    """
    Find the node whose direct children represent assembly components.

    Zoo's sample STEP-to-glTF output commonly has one scene root and one
    assembly node beneath it. This function walks through single-child wrapper
    nodes until it reaches the first node with multiple children.
    """
    nodes = gltf["nodes"]
    root_indices = _active_scene_root_indices(gltf)

    if len(root_indices) > 1:
        # Several scene roots already look like top-level components.
        # A virtual parent cannot be represented by one node index, so use
        # the first root only when it itself has multiple children.
        first_root = root_indices[0]
        children = nodes[first_root].get("children", [])
        if isinstance(children, list) and len(children) > 1:
            return first_root

        raise GltfEnrichmentError(
            "The active scene contains multiple roots and no unambiguous "
            "assembly parent node."
        )

    current_index = root_indices[0]
    visited: set[int] = set()

    while True:
        if current_index in visited:
            raise GltfEnrichmentError(
                "Cycle detected while locating the assembly root."
            )

        visited.add(current_index)
        node = nodes[current_index]
        children = node.get("children", [])

        if not isinstance(children, list):
            children = []

        valid_children = [
            child
            for child in children
            if isinstance(child, int)
            and 0 <= child < len(nodes)
        ]

        if len(valid_children) != 1:
            return current_index

        # Stop walking if the current node already contains geometry.
        if "mesh" in node:
            return current_index

        current_index = valid_children[0]


def _count_meshes(
    nodes: list[dict[str, Any]],
    node_index: int,
) -> int:
    count = 0
    stack = [node_index]
    visited: set[int] = set()

    while stack:
        current = stack.pop()

        if current in visited:
            continue

        visited.add(current)
        node = nodes[current]

        if isinstance(node.get("mesh"), int):
            count += 1

        children = node.get("children", [])
        if isinstance(children, list):
            stack.extend(
                child
                for child in children
                if isinstance(child, int)
                and 0 <= child < len(nodes)
            )

    return count


def get_top_level_component_nodes(
    gltf: Mapping[str, Any],
) -> list[ComponentNode]:
    """Return the direct component children of the assembly parent."""
    nodes = gltf["nodes"]
    parent_index = _find_component_parent_index(gltf)
    parent = nodes[parent_index]

    children = parent.get("children", [])
    if not isinstance(children, list):
        children = []

    component_nodes: list[ComponentNode] = []

    for child_position, node_index in enumerate(children):
        if (
            not isinstance(node_index, int)
            or node_index < 0
            or node_index >= len(nodes)
        ):
            continue

        node = nodes[node_index]
        component_nodes.append(
            ComponentNode(
                node_index=node_index,
                child_position=child_position,
                mesh_count=_count_meshes(nodes, node_index),
                child_count=len(node.get("children", []))
                if isinstance(node.get("children", []), list)
                else 0,
                original_name=node.get("name")
                if isinstance(node.get("name"), str)
                else None,
            )
        )

    if not component_nodes:
        raise GltfEnrichmentError(
            "No top-level component nodes were found."
        )

    return component_nodes


def load_verified_overrides(
    config_path: str | Path | None,
) -> dict[str, int]:
    """
    Load sample-specific, manually verified part-to-node mappings.

    Expected JSON:
    {
      "Рычаг": 17,
      "Храповое колесо": 8
    }
    """
    if config_path is None:
        return {}

    path = Path(config_path)

    if not path.exists():
        return {}

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GltfEnrichmentError(
            f"Invalid component mapping JSON: {path}"
        ) from exc

    if not isinstance(raw, dict):
        raise GltfEnrichmentError(
            "Component mapping JSON must be an object."
        )

    result: dict[str, int] = {}

    for name, node_index in raw.items():
        if not isinstance(name, str) or not isinstance(node_index, int):
            raise GltfEnrichmentError(
                "Every component mapping entry must be "
                '"part name": integer node index.'
            )

        result[normalize_cad_name(name)] = node_index

    return result


def write_component_inventory(
    gltf_path: str | Path,
    output_path: str | Path,
) -> dict[str, Any]:
    """
    Write a debug inventory of top-level component node indexes.

    Use this to identify the correct manually verified node index for a
    sample part. The inventory does not alter the glTF.
    """
    source_path = Path(gltf_path)
    output = Path(output_path)
    gltf = _read_gltf(source_path)

    components = get_top_level_component_nodes(gltf)

    inventory = {
        "gltf": str(source_path),
        "component_count": len(components),
        "components": [
            {
                "node_index": component.node_index,
                "child_position": component.child_position,
                "mesh_count": component.mesh_count,
                "child_count": component.child_count,
                "original_name": component.original_name,
            }
            for component in components
        ],
    }

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            inventory,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return inventory


def add_step_component_names_to_gltf(
    gltf_path: str | Path,
    step_part_names: list[str],
    verified_overrides: Mapping[str, int] | None = None,
    verified_overrides_path: str | Path | None = None,
    *,
    allow_positional_fallback: bool = True,
) -> dict[str, Any]:
    """
    Enrich top-level glTF component nodes with STEP product names.

    Mapping priority:
      1. Manually verified node-index overrides.
      2. Positional fallback for names that do not have an override.

    Important:
      Positional fallback is not guaranteed to be correct because STEP PRODUCT
      order is not guaranteed to match glTF node order. For a submission demo,
      critical parts should use verified overrides. Set
      allow_positional_fallback=False to avoid any unverified assignment.
    """
    path = Path(gltf_path)
    gltf = _read_gltf(path)
    nodes = gltf["nodes"]
    components = get_top_level_component_nodes(gltf)

    overrides = load_verified_overrides(
        verified_overrides_path
    )

    if verified_overrides:
        for name, node_index in verified_overrides.items():
            if not isinstance(node_index, int):
                raise GltfEnrichmentError(
                    f"Verified node index for {name!r} must be an integer."
                )
            overrides[normalize_cad_name(name)] = node_index

    valid_node_indices = {
        component.node_index
        for component in components
    }

    normalized_step_names = [
        (
            name,
            normalize_cad_name(name),
        )
        for name in step_part_names
        if str(name).strip()
    ]

    # Clear names previously assigned by BOM-MetricGuard so that stale,
    # positional labels cannot remain on the wrong node.
    for node in nodes:
        extras = node.get("extras")
        if (
            isinstance(extras, dict)
            and extras.get("metricGuardAssigned")
        ):
            node.pop("name", None)
            extras.pop("metricGuardAssigned", None)
            extras.pop("metricGuardMappingMethod", None)
            extras.pop("metricGuardSourceName", None)

    mapping_rows: list[dict[str, Any]] = []
    assigned_node_indices: set[int] = set()
    overridden_part_names: set[str] = set()

    # Apply verified mappings first.
    for original_name, normalized_name in normalized_step_names:
        node_index = overrides.get(normalized_name)

        if node_index is None:
            continue

        if node_index not in valid_node_indices:
            raise GltfEnrichmentError(
                f"Verified node index {node_index} for {original_name!r} "
                "is not a top-level component node."
            )

        if node_index in assigned_node_indices:
            raise GltfEnrichmentError(
                f"Verified node index {node_index} is assigned more than once."
            )

        node = nodes[node_index]
        node["name"] = original_name
        extras = node.setdefault("extras", {})
        extras["metricGuardAssigned"] = True
        extras["metricGuardMappingMethod"] = "verified_override"
        extras["metricGuardSourceName"] = original_name

        assigned_node_indices.add(node_index)
        overridden_part_names.add(normalized_name)

        mapping_rows.append(
            {
                "step_name": original_name,
                "normalized_name": normalized_name,
                "node_index": node_index,
                "method": "verified_override",
                "verified": True,
            }
        )

    # Optional fallback for non-critical or still-unmapped names.
    if allow_positional_fallback:
        available_components = [
            component
            for component in components
            if component.node_index not in assigned_node_indices
        ]

        remaining_names = [
            (original_name, normalized_name)
            for original_name, normalized_name in normalized_step_names
            if normalized_name not in overridden_part_names
        ]

        for component, (
            original_name,
            normalized_name,
        ) in zip(available_components, remaining_names):
            node = nodes[component.node_index]
            node["name"] = original_name
            extras = node.setdefault("extras", {})
            extras["metricGuardAssigned"] = True
            extras["metricGuardMappingMethod"] = "positional_fallback"
            extras["metricGuardSourceName"] = original_name

            assigned_node_indices.add(
                component.node_index
            )

            mapping_rows.append(
                {
                    "step_name": original_name,
                    "normalized_name": normalized_name,
                    "node_index": component.node_index,
                    "method": "positional_fallback",
                    "verified": False,
                }
            )

    gltf.setdefault("extras", {})
    gltf["extras"]["bomMetricGuard"] = {
        "component_count": len(components),
        "step_product_count": len(normalized_step_names),
        "assigned_count": len(mapping_rows),
        "verified_count": sum(
            1
            for row in mapping_rows
            if row["verified"]
        ),
        "uses_positional_fallback": any(
            row["method"] == "positional_fallback"
            for row in mapping_rows
        ),
    }

    path.write_text(
        json.dumps(
            gltf,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    return {
        "component_count": len(components),
        "step_product_count": len(normalized_step_names),
        "assigned_count": len(mapping_rows),
        "verified_count": sum(
            1
            for row in mapping_rows
            if row["verified"]
        ),
        "unassigned_component_node_indices": [
            component.node_index
            for component in components
            if component.node_index
            not in assigned_node_indices
        ],
        "mappings": mapping_rows,
        "component_inventory": [
            {
                "node_index": component.node_index,
                "child_position": component.child_position,
                "mesh_count": component.mesh_count,
                "child_count": component.child_count,
                "original_name": component.original_name,
            }
            for component in components
        ],
    }