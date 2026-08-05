from __future__ import annotations

import base64
import json
import re
import tempfile
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from backend.gltf_enricher import write_component_inventory

from backend.audit import audit_project
from backend.problem_part_service import inspect_problem_part
from backend.zoo_client import convert_step_to_gltf


def make_anchor(value: str) -> str:
    normalized = value.casefold()
    normalized = re.sub(r"[^a-zа-яё0-9]+", "-", normalized)
    return normalized.strip("-") or "assembly"


def normalize_part_name(value: str) -> str:
    value = Path(value).stem.casefold()
    value = re.sub(r"[^a-zа-яё0-9]+", " ", value)
    return " ".join(value.split())


def build_problem_parts(report: dict[str, Any]) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()

    for finding in report.get("findings", []):
        if finding.get("severity") != "critical":
            continue

        part = str(finding.get("part") or "Assembly")
        normalized = normalize_part_name(part)

        if normalized in seen:
            continue

        seen.add(normalized)
        result.append(
            {
                "part": part,
                "normalized": normalized,
                "anchor": f"problem-{make_anchor(part)}",
                "message": str(finding.get("message") or ""),
            }
        )

    return result


def clear_audit_state() -> None:
    for key in (
        "model_bytes",
        "audit_report",
        "gltf_mapping",
        "selected_problem_part",
        "selected_issue_part",
        "isolated_problem_part",
        "pending_inspection_part",
        "isolated_part_inspection",
        "source_archive_name",
        "source_archive_bytes",
        "source_step_name",
        "source_step_bytes",
        "component_inventory",
        "critical_part_models",
        "critical_part_model_debug",
    ):
        st.session_state.pop(key, None)


def render_gltf_viewer(
    model_bytes: bytes,
    problem_parts: list[dict[str, str]],
    selected_part: str | None = None,
    isolated_part: str | None = None,
    height: int = 560,
    standalone_part: bool = False,
    critical_part_models: list[dict[str, Any]]
    | None = None,
) -> None:      
    encoded_model = base64.b64encode(model_bytes).decode("ascii")
    problems_json = json.dumps(problem_parts, ensure_ascii=False)
    selected_part_json = json.dumps(
        normalize_part_name(selected_part or ""),
        ensure_ascii=False,
    )
    isolated_part_json = json.dumps(
        normalize_part_name(isolated_part or ""),
        ensure_ascii=False,
    )

    standalone_part_json = json.dumps(standalone_part)

    critical_models_payload = []

    for item in critical_part_models or []:
        model = item.get("model_bytes")

        if not isinstance(model, bytes):
            continue

        critical_models_payload.append(
            {
                "part": item["part"],
                "normalized": item["normalized"],
                "anchor": item["anchor"],
                "model": base64.b64encode(
                    model
                ).decode("ascii"),
            }
        )

    critical_models_json = json.dumps(
        critical_models_payload,
        ensure_ascii=False,
    )

    html = f"""
    <style>
        html, body {{
            margin: 0;
            background: #15171a;
            color: #f8fafc;
            font-family: Inter, system-ui, sans-serif;
        }}

        #viewer-shell {{
            position: relative;
            width: 100%;
            height: {height}px;
            background: radial-gradient(circle at 50% 35%, #2b3038, #141619 68%);
            border: 1px solid #343942;
            border-radius: 14px;
            overflow: hidden;
        }}

        #viewer {{
            width: 100%;
            height: 100%;
        }}

        #legend {{
            position: absolute;
            top: 14px;
            left: 14px;
            display: flex;
            gap: 12px;
            padding: 8px 10px;
            background: rgba(15, 18, 22, 0.82);
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 9px;
            backdrop-filter: blur(8px);
            font-size: 12px;
            pointer-events: none;
        }}

        .legend-item {{
            display: flex;
            align-items: center;
            gap: 6px;
        }}

        .dot {{
            width: 10px;
            height: 10px;
            border-radius: 999px;
        }}

        #tooltip {{
            position: absolute;
            display: none;
            z-index: 10;
            max-width: 280px;
            padding: 8px 10px;
            color: white;
            background: rgba(15, 18, 22, 0.94);
            border: 1px solid rgba(255, 255, 255, 0.16);
            border-radius: 8px;
            font-size: 12px;
            pointer-events: none;
        }}

        #status {{
            position: absolute;
            right: 14px;
            bottom: 14px;
            max-width: 55%;
            padding: 8px 10px;
            background: rgba(15, 18, 22, 0.82);
            border: 1px solid rgba(255, 255, 255, 0.12);
            border-radius: 9px;
            font-size: 12px;
            color: #cbd5e1;
            pointer-events: none;
        }}

        #reset-view {{
            position: absolute;
            top: 14px;
            right: 14px;
            z-index: 10;
            padding: 8px 12px;
            color: #f8fafc;
            background: rgba(15, 18, 22, 0.88);
            border: 1px solid rgba(255, 255, 255, 0.16);
            border-radius: 8px;
            cursor: pointer;
        }}
    </style>

    <div id="viewer-shell">
        <div id="viewer"></div>
        <div id="legend">
            <div class="legend-item">
                <span class="dot" style="background:#ef4444"></span>
                Critical
            </div>
            <div class="legend-item">
                <span class="dot" style="background:#f97316"></span>
                Selected
            </div>
        </div>
        <button id="reset-view">Show full assembly</button>
        <div id="tooltip"></div>
        <div id="status">Loading assembly…</div>
    </div>

    <script type="module">
        import * as THREE from "https://cdn.jsdelivr.net/npm/three@0.179.1/+esm";
        import {{ OrbitControls }} from "https://cdn.jsdelivr.net/npm/three@0.179.1/examples/jsm/controls/OrbitControls.js/+esm";
        import {{ GLTFLoader }} from "https://cdn.jsdelivr.net/npm/three@0.179.1/examples/jsm/loaders/GLTFLoader.js/+esm";

        const problems = {problems_json};
        const initiallySelectedPart = {selected_part_json};
        const initiallyIsolatedPart = {isolated_part_json};
        const standalonePart = {standalone_part_json};
        const criticalModels = {critical_models_json};

        const container = document.getElementById("viewer");
        const tooltip = document.getElementById("tooltip");
        const status = document.getElementById("status");

        const normalize = (value) => String(value || "")
            .toLocaleLowerCase("ru-RU")
            .replace(/\\.(sldprt|step|stp)$/i, "")
            .replace(/[^a-zа-яё0-9]+/gi, " ")
            .trim()
            .replace(/\\s+/g, " ");

        const problemByName = new Map(
            problems.map((problem) => [
                normalize(problem.normalized || problem.part),
                problem,
            ])
        );

        const scene = new THREE.Scene();
        scene.background = new THREE.Color(0x15171a);

        const camera = new THREE.PerspectiveCamera(
            45,
            container.clientWidth / container.clientHeight,
            0.001,
            10000,
        );

        const renderer = new THREE.WebGLRenderer({{ antialias: true }});
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        renderer.setSize(container.clientWidth, container.clientHeight);
        renderer.outputColorSpace = THREE.SRGBColorSpace;
        container.appendChild(renderer.domElement);

        const controls = new OrbitControls(camera, renderer.domElement);
        controls.enableDamping = true;

        scene.add(new THREE.HemisphereLight(0xffffff, 0x40454f, 2.4));

        const keyLight = new THREE.DirectionalLight(0xffffff, 3.1);
        keyLight.position.set(5, 10, 7);
        scene.add(keyLight);

        const fillLight = new THREE.DirectionalLight(0x9dc1ff, 1.4);
        fillLight.position.set(-7, 4, -5);
        scene.add(fillLight);

        const raycaster = new THREE.Raycaster();
        const pointer = new THREE.Vector2();
        const clickableMeshes = [];
        const matched = new Map();

        let selectedRoot = null;
        let isolatedRoot = null;
        let assemblyModel = null;

        let assemblyCameraPosition = null;
        let assemblyTarget = null;
        let assemblyCameraNear = null;
        let assemblyCameraFar = null;

        function findProblemForObject(object) {{
            let current = object;

            while (current) {{
                const objectName = normalize(current.name);

                for (const [problemName, problem] of problemByName) {{
                    if (
                        objectName &&
                        (
                            objectName === problemName ||
                            objectName.includes(problemName) ||
                            problemName.includes(objectName)
                        )
                    ) {{
                        return problem;
                    }}
                }}

                current = current.parent;
            }}

            return null;
        }}

        function cloneMaterial(material) {{
            return Array.isArray(material)
                ? material.map((item) => item.clone())
                : material.clone();
        }}

        function rememberOriginalMaterial(object) {{
            if (!object.isMesh) {{
                return;
            }}

            if (!object.userData.metricGuardOriginalMaterial) {{
                object.userData.metricGuardOriginalMaterial =
                    cloneMaterial(object.material);
            }}
        }}

        function restoreOriginalMaterial(object) {{
            if (
                object.isMesh &&
                object.userData.metricGuardOriginalMaterial
            ) {{
                object.material = cloneMaterial(
                    object.userData.metricGuardOriginalMaterial
                );
                object.material.needsUpdate = true;
            }}
        }}

        function setMaterialColor(material, color) {{
            const materials = Array.isArray(material)
                ? material
                : [material];

            for (const item of materials) {{
                if (item.color) {{
                    item.color.set(color);
                }}

                item.transparent = false;
                item.opacity = 1;
                item.depthWrite = true;

                if (item.emissive) {{
                    item.emissive.set(
                        color === 0xf97316
                            ? 0x5a2100
                            : 0x3b0707
                    );
                    item.emissiveIntensity = 0.35;
                }}

                item.needsUpdate = true;
            }}
        }}

        function colorProblemRoot(root, color) {{
            root.traverse((object) => {{
                if (!object.isMesh) {{
                    return;
                }}

                rememberOriginalMaterial(object);
                object.material = cloneMaterial(
                    object.userData.metricGuardOriginalMaterial
                );
                setMaterialColor(object.material, color);
            }});
        }}

        function isDescendantOf(object, parent) {{
            let current = object;

            while (current) {{
                if (current === parent) {{
                    return true;
                }}

                current = current.parent;
            }}

            return false;
        }}

        function applyGhostMaterial(object) {{
            if (!object.isMesh) {{
                return;
            }}

            rememberOriginalMaterial(object);
            object.material = cloneMaterial(
                object.userData.metricGuardOriginalMaterial
            );

            const materials = Array.isArray(object.material)
                ? object.material
                : [object.material];

            for (const material of materials) {{
                material.transparent = true;
                material.opacity = 0.08;
                material.depthWrite = false;

                if (material.color) {{
                    material.color.set(0x9ca3af);
                }}

                if (material.emissive) {{
                    material.emissive.set(0x000000);
                    material.emissiveIntensity = 0;
                }}

                material.needsUpdate = true;
            }}
        }}

        function restoreFullAssembly() {{
            if (!assemblyModel) {{
                return;
            }}

            assemblyModel.traverse((object) => {{
                if (!object.isMesh) {{
                    return;
                }}

                object.visible = true;
                restoreOriginalMaterial(object);
            }});

            for (const root of matched.values()) {{
                colorProblemRoot(root, 0xef4444);
            }}

            selectedRoot = null;
            isolatedRoot = null;
        }}

        function focusOnObject(object) {{
            object.updateWorldMatrix(true, true);

            const box = new THREE.Box3().setFromObject(object);

            if (box.isEmpty()) {{
                status.textContent = "Selected part has no visible geometry.";
                return;
            }}

            const center = box.getCenter(new THREE.Vector3());
            const sphere = box.getBoundingSphere(new THREE.Sphere());
            const radius = Math.max(sphere.radius, 0.001);

            const verticalFov = THREE.MathUtils.degToRad(camera.fov);
            const horizontalFov = 2 * Math.atan(
                Math.tan(verticalFov / 2) * camera.aspect
            );

            const distanceForHeight =
                radius / Math.sin(verticalFov / 2);
            const distanceForWidth =
                radius / Math.sin(horizontalFov / 2);
            const distance =
                Math.max(distanceForHeight, distanceForWidth) * 1.65;

            const direction = camera.position
                .clone()
                .sub(controls.target);

            if (direction.lengthSq() < 0.000001) {{
                direction.set(1, 0.8, 1);
            }}

            direction.normalize();

            camera.position.copy(
                center.clone().add(
                    direction.multiplyScalar(distance)
                )
            );
            controls.target.copy(center);

            camera.near = Math.max(distance / 10000, 0.0001);
            camera.far = Math.max(distance * 100, 10000);
            camera.updateProjectionMatrix();
            controls.update();
        }}

        function ghostIsolate(root) {{
            if (!assemblyModel || !root) {{
                return;
            }}

            restoreFullAssembly();

            assemblyModel.traverse((object) => {{
                if (
                    object.isMesh &&
                    !isDescendantOf(object, root)
                ) {{
                    applyGhostMaterial(object);
                }}
            }});

            colorProblemRoot(root, 0xf97316);
            selectedRoot = root;
            isolatedRoot = root;

            scene.updateMatrixWorld(true);
            focusOnObject(root);
        }}

        function findMatchedRootByPart(partName) {{
            const normalizedPart = normalize(partName);

            for (const root of matched.values()) {{
                const problem = root.userData.metricGuardProblem;

                if (
                    problem &&
                    normalize(problem.part) === normalizedPart
                ) {{
                    return root;
                }}
            }}

            return null;
        }}

        function objectHasGeometry(object) {{
            let found = false;

            object.traverse((child) => {{
                if (child.isMesh && child.geometry) {{
                    found = true;
                }}
            }});

            return found;
        }}

        function findAssemblyComponentRoots(model) {{
            let current = model;

            while (true) {{
                const geometryChildren = current.children.filter(
                    (child) => objectHasGeometry(child)
                );

                if (geometryChildren.length > 1) {{
                    return geometryChildren;
                }}

                if (
                    current.children.length !== 1 ||
                    current.isMesh
                ) {{
                    break;
                }}

                current = current.children[0];
            }}

            const directCandidates = current.children.filter(
                (child) => objectHasGeometry(child)
            );

            if (directCandidates.length > 0) {{
                return directCandidates;
            }}

            const candidates = [];

            current.traverse((object) => {{
                if (
                    object !== current &&
                    objectHasGeometry(object)
                ) {{
                    const geometryChildren =
                        object.children.filter(
                            (child) =>
                                objectHasGeometry(child)
                        );

                    if (geometryChildren.length === 0) {{
                        candidates.push(object);
                    }}
                }}
            }});

            return candidates;
        }}

        function getGeometrySignature(object) {{
            object.updateWorldMatrix(true, true);

            const box = new THREE.Box3().setFromObject(object);
            const size = box.getSize(new THREE.Vector3());

            const dimensions = [
                Math.abs(size.x),
                Math.abs(size.y),
                Math.abs(size.z),
            ].sort((a, b) => b - a);

            const largest = Math.max(
                dimensions[0],
                1e-9
            );

            let vertexCount = 0;
            let triangleCount = 0;
            let meshCount = 0;

            object.traverse((child) => {{
                if (!child.isMesh || !child.geometry) {{
                    return;
                }}

                meshCount += 1;

                const position =
                    child.geometry.getAttribute("position");

                if (position) {{
                    vertexCount += position.count;
                }}

                if (child.geometry.index) {{
                    triangleCount +=
                        child.geometry.index.count / 3;
                }} else if (position) {{
                    triangleCount +=
                        position.count / 3;
                }}
            }});

            return {{
                bboxRatios: dimensions.map(
                    (value) => value / largest
                ),
                vertexCount,
                triangleCount,
                meshCount,
            }};
        }}

        function relativeDifference(a, b) {{
            return Math.abs(a - b) / Math.max(
                Math.abs(a),
                Math.abs(b),
                1
            );
        }}

        function signatureDistance(source, candidate) {{
            const bboxDistance =
                Math.abs(source.bboxRatios[0] - candidate.bboxRatios[0]) +
                Math.abs(source.bboxRatios[1] - candidate.bboxRatios[1]) +
                Math.abs(source.bboxRatios[2] - candidate.bboxRatios[2]);

            const triangleDistance =
                relativeDifference(
                    source.triangleCount,
                    candidate.triangleCount
                );

            const vertexDistance =
                relativeDifference(
                    source.vertexCount,
                    candidate.vertexCount
                );

            const meshDistance =
                relativeDifference(
                    source.meshCount,
                    candidate.meshCount
                );
            const topologyDistance = triangleDistance + vertexDistance + meshDistance;

            return {{
                bboxDistance,
                topologyDistance,

                // Shape proportions are the main signal.
                // Tessellation counts are only a weak tie-breaker.
                score:
                    bboxDistance * 2 +
                    topologyDistance * 1.5,
            }};
        }}

        async function loadGltfFromBase64(encodedModel) {{
            return new Promise((resolve, reject) => {{
                const url =
                    "data:model/gltf+json;base64," +
                    encodedModel;
        
                loader.load(
                    url,
                    (gltf) => resolve(gltf.scene),
                    undefined,
                    reject
                );
            }});
        }}

        async function mapCriticalPartsByGeometry(model) {{
            const candidates =
                findAssemblyComponentRoots(model);

            const candidateSignatures =
                candidates.map((candidate, index) => ({{
                    candidate,
                    index,
                    signature:
                        getGeometrySignature(candidate),
                }}));

            console.group("Assembly geometry candidates");

            candidateSignatures.forEach((entry) => {{
                console.log({{
                    candidateIndex: entry.index,
                    name: entry.candidate.name,
                    type: entry.candidate.type,
                    childCount:
                        entry.candidate.children.length,
                    signature: entry.signature,
                }});
            }});

            console.groupEnd();

            const usedCandidateIndexes = new Set();
            const unresolved = [];
            const mappingResults = [];

            for (const criticalModel of criticalModels) {{
                try {{
                    const sourceScene =
                        await loadGltfFromBase64(
                            criticalModel.model
                        );

                    const sourceSignature =
                        getGeometrySignature(sourceScene);

                    const ranked = candidateSignatures
                        .filter(
                            (entry) =>
                                !usedCandidateIndexes.has(
                                    entry.index
                                )
                        )
                        .map((entry) => {{
                            const distance = signatureDistance(sourceSignature, entry.signature);
                            return {{
                                ...entry,
                                score: distance.score,
                                bboxDistance: distance.bboxDistance,
                                topologyDistance: distance.topologyDistance,
                                }};
                        }})
                        .sort(
                            (a, b) => a.score - b.score
                        );

                    const best = ranked[0];
                    const second = ranked[1];

                    console.log(
                        "Geometry mapping:",
                        criticalModel.part,
                        {{
                            sourceSignature,
                            candidates: ranked
                                .slice(0, 5)
                                .map((entry) => ({{
                                    candidateIndex:
                                        entry.index,
                                    score:
                                        entry.score,
                                    bboxDistance:
                                        entry.bboxDistance,
                                    topologyDistance:
                                        entry.topologyDistance,
                                    signature:
                                        entry.signature,
                                }})),
                        }}
                    );

                    if (!best) {{
                        unresolved.push(
                            criticalModel.part
                        );

                        mappingResults.push({{
                            part: criticalModel.part,
                            matched: false,
                            reason: "no_candidate",
                            bestScore: null,
                            secondScore: null,
                            candidateIndex: null,
                        }});

                        continue;
                    }}

                    const acceptableShape = best.score < 1.5 && best.topologyDistance < 0.65;

                    const sufficientlyDistinct =
                        !second || second.score > best.score * 1.15;
                    const acceptable = acceptableShape;
                    const uniqueEnough = sufficientlyDistinct;

                    if (
                        !acceptable ||
                        !uniqueEnough
                    ) {{
                        unresolved.push(
                            criticalModel.part
                        );

                        mappingResults.push({{
                            part: criticalModel.part,
                            matched: false,
                            reason: !acceptable
                                ? "shape_mismatch"
                                : "ambiguous",
                            bestScore: best.score,
                            bestBboxDistance:
                                best.bboxDistance,
                            secondScore: second
                                ? second.score
                                : null,
                            secondBboxDistance: second
                                ? second.bboxDistance
                                : null,
                            candidateIndex: best.index,
                        }});

                        continue;
                    }}

                    const problem =
                        problemByName.get(
                            normalize(
                                criticalModel.normalized ||
                                criticalModel.part
                            )
                        );

                    if (!problem) {{
                        unresolved.push(
                            criticalModel.part
                        );

                        mappingResults.push({{
                            part: criticalModel.part,
                            matched: false,
                            reason: "problem_not_found",
                            bestScore: best.score,
                            secondScore: second
                                ? second.score
                                : null,
                            candidateIndex: best.index,
                        }});

                        continue;
                    }}

                    const root = best.candidate;

                    root.name = criticalModel.part;
                    root.userData.metricGuardProblem =
                        problem;
                    root.userData.metricGuardMapping = {{
                        method: "geometry_signature",
                        score: best.score,
                        candidateIndex: best.index,
                    }};

                    matched.set(
                        problem.anchor,
                        root
                    );
                    mappingResults.push({{
                        part: criticalModel.part,
                        matched: true,
                        reason: "matched",
                        bestScore: best.score,
                        bestBboxDistance:
                            best.bboxDistance,
                        secondScore: second
                            ? second.score
                            : null,
                        secondBboxDistance: second
                            ? second.bboxDistance
                            : null,
                        candidateIndex: best.index,
                    }});
                    usedCandidateIndexes.add(
                        best.index
                    );

                }} catch (error) {{
                    console.error(
                        "Could not map critical part:",
                        criticalModel.part,
                        error
                    );

                    unresolved.push(
                        criticalModel.part
                    );

                    mappingResults.push({{
                        part: criticalModel.part,
                        matched: false,
                        reason: "exception",
                        error: String(error),
                        bestScore: null,
                        secondScore: null,
                        candidateIndex: null,
                    }});
                }}
            }}

            console.table(mappingResults);

            return {{
                unresolved,
                results: mappingResults,
            }};
        }}

        const loader = new GLTFLoader();
        const modelUrl = "data:model/gltf+json;base64,{encoded_model}";

        loader.load(
            modelUrl,
            async (gltf) => {{
                const model = gltf.scene;
                assemblyModel = model;
                scene.add(model);

                model.traverse((object) => {{
                    if (!object.isMesh) {{
                        return;
                    }}

                    rememberOriginalMaterial(object);
                    clickableMeshes.push(object);
                }});

                const box = new THREE.Box3().setFromObject(model);
                const size = box.getSize(new THREE.Vector3());
                const center = box.getCenter(new THREE.Vector3());

                model.position.sub(center);
                model.updateMatrixWorld(true);

                const mappingOutcome =
                    standalonePart
                        ? {{
                            unresolved: [],
                            results: [],
                        }}
                        : await mapCriticalPartsByGeometry(
                            model
                        );

                const unresolvedParts =
                    mappingOutcome.unresolved;

                for (const root of matched.values()) {{
                    colorProblemRoot(root, 0xef4444);
                }}

                const maxDimension = Math.max(
                    size.x,
                    size.y,
                    size.z,
                    0.001,
                );

                camera.position.set(
                    maxDimension * 1.55,
                    maxDimension * 1.05,
                    maxDimension * 1.55,
                );
                camera.near = Math.max(
                    maxDimension / 10000,
                    0.0001,
                );
                camera.far = Math.max(
                    maxDimension * 100,
                    10000,
                );
                camera.updateProjectionMatrix();

                controls.target.set(0, 0, 0);
                controls.update();
                scene.updateMatrixWorld(true);

                assemblyCameraPosition = camera.position.clone();
                assemblyTarget = controls.target.clone();
                assemblyCameraNear = camera.near;
                assemblyCameraFar = camera.far;

                if (initiallyIsolatedPart) {{
                    const root = findMatchedRootByPart(
                        initiallyIsolatedPart
                    );

                    if (root) {{
                        const problem =
                            root.userData.metricGuardProblem;
                        ghostIsolate(root);
                        status.textContent =
                            `Isolated: ${{problem.part}}`;
                    }}
                }} else if (initiallySelectedPart) {{
                    const root = findMatchedRootByPart(
                        initiallySelectedPart
                    );

                    if (root) {{
                        const problem =
                            root.userData.metricGuardProblem;
                        selectedRoot = root;
                        colorProblemRoot(root, 0xf97316);
                        focusOnObject(root);
                        status.textContent =
                            `Selected: ${{problem.part}}`;
                    }}
                }}

                if (!selectedRoot) {{
                    if (standalonePart) {{
                        status.textContent =
                            "Native part selected from a critical audit finding.";
                    }} else if (problems.length === 0) {{
                        status.textContent =
                            "No critical parts in the audit report.";
                    }} else if (matched.size === 0) {{
                        status.textContent =
                            unresolvedParts.length > 0
                                ? `Unresolved: ${{unresolvedParts.join(", ")}}`
                                : "Critical findings exist, but no matching glTF components were found.";
                    }} else if (unresolvedParts.length > 0) {{
                        status.textContent =
                            `${{matched.size}} of ${{problems.length}} matched. ` +
                            `Unresolved: ${{unresolvedParts.join(", ")}}`;
                    }} else {{
                        status.textContent =
                            `${{matched.size}} of ${{problems.length}} ` +
                            "critical parts matched. Click a red part to select it.";
                    }}
                }}
            }},
            undefined,
            (error) => {{
                console.error(error);
                status.textContent = "Could not load the 3D model.";
            }},
        );

        document
            .getElementById("reset-view")
            .addEventListener("click", () => {{
                if (
                    !assemblyCameraPosition ||
                    !assemblyTarget
                ) {{
                    return;
                }}

                restoreFullAssembly();

                camera.position.copy(assemblyCameraPosition);
                controls.target.copy(assemblyTarget);
                camera.near = assemblyCameraNear;
                camera.far = assemblyCameraFar;
                camera.updateProjectionMatrix();
                controls.update();

                status.textContent =
                    `${{matched.size}} of ` +
                    `${{problems.length}} critical parts matched.`;
            }});

        function updatePointer(event) {{
            const rect =
                renderer.domElement.getBoundingClientRect();

            pointer.x =
                ((event.clientX - rect.left) / rect.width) * 2 - 1;
            pointer.y =
                -((event.clientY - rect.top) / rect.height) * 2 + 1;
        }}

        renderer.domElement.addEventListener(
            "pointermove",
            (event) => {{
                updatePointer(event);
                raycaster.setFromCamera(pointer, camera);

                const hits = raycaster.intersectObjects(
                    clickableMeshes,
                    true,
                );
                const hit = hits.find((item) =>
                    findProblemForObject(item.object)
                );

                if (!hit) {{
                    tooltip.style.display = "none";
                    renderer.domElement.style.cursor = "grab";
                    return;
                }}

                const problem =
                    findProblemForObject(hit.object);

                renderer.domElement.style.cursor = "pointer";
                tooltip.style.display = "block";
                tooltip.style.left =
                    `${{event.offsetX + 14}}px`;
                tooltip.style.top =
                    `${{event.offsetY + 14}}px`;
                tooltip.textContent =
                    `${{problem.part}} — click to locate`;
            }},
        );

        renderer.domElement.addEventListener(
            "click",
            (event) => {{
                updatePointer(event);
                raycaster.setFromCamera(pointer, camera);

                const hits = raycaster.intersectObjects(
                    clickableMeshes,
                    true,
                );
                const hit = hits.find((item) =>
                    findProblemForObject(item.object)
                );

                if (!hit) {{
                    return;
                }}

                const problem =
                    findProblemForObject(hit.object);

                let root = hit.object;
                while (
                    root.parent &&
                    !root.userData.metricGuardProblem
                ) {{
                    root = root.parent;
                }}

                restoreFullAssembly();
                selectedRoot = root;
                colorProblemRoot(root, 0xf97316);
                focusOnObject(root);
                status.textContent =
                    `Selected: ${{problem.part}}`;
            }},
        );

        renderer.domElement.addEventListener(
            "pointerleave",
            () => {{
                tooltip.style.display = "none";
            }},
        );

        function animate() {{
            requestAnimationFrame(animate);
            controls.update();
            renderer.render(scene, camera);
        }}

        animate();

        window.addEventListener("resize", () => {{
            camera.aspect =
                container.clientWidth / container.clientHeight;
            camera.updateProjectionMatrix();
            renderer.setSize(
                container.clientWidth,
                container.clientHeight,
            );
        }});
    </script>
    """

    components.html(html, height=height, scrolling=False)


def render_summary(report: dict[str, Any]) -> None:
    summary = report["summary"]

    critical_col, warning_col = st.columns(2)
    info_col, parts_col = st.columns(2)

    critical_col.metric("Critical", summary["critical"])
    warning_col.metric("Warnings", summary["warnings"])
    info_col.metric("Info", summary["info"])
    parts_col.metric(
        "Native parts",
        report["native_project"]["parts_count"],
    )


def render_problem_controls(
    problem_parts: list[dict[str, str]],
) -> None:
    st.markdown("#### Problem parts")

    if not problem_parts:
        st.success("No critical part-level issues.")
        return

    for index, problem in enumerate(problem_parts):
        with st.container(border=True):
            st.markdown(f"**🔴 {problem['part']}**")

            locate_col, isolate_col = st.columns(2)
            inspect_col, details_col = st.columns(2)

            if locate_col.button(
                "Locate in 3D",
                key=f"locate-problem-{index}",
                use_container_width=True,
            ):
                st.session_state["selected_problem_part"] = (
                    problem["part"]
                )
                st.session_state.pop(
                    "isolated_problem_part",
                    None,
                )
                st.rerun()

            if isolate_col.button(
                "Ghost isolate",
                key=f"isolate-problem-{index}",
                use_container_width=True,
            ):
                st.session_state["isolated_problem_part"] = (
                    problem["part"]
                )
                st.session_state.pop(
                    "selected_problem_part",
                    None,
                )
                st.rerun()

            if inspect_col.button(
                "Inspect part",
                key=f"inspect-problem-{index}",
                use_container_width=True,
            ):
                st.session_state["pending_inspection_part"] = (
                    problem["part"]
                )
                st.rerun()

            if details_col.button(
                "Read issue",
                key=f"read-problem-{index}",
                use_container_width=True,
            ):
                st.session_state["selected_issue_part"] = (
                    problem["part"]
                )
                st.rerun()

    selected_issue = st.session_state.get(
        "selected_issue_part"
    )

    if selected_issue:
        matching_problem = next(
            (
                problem
                for problem in problem_parts
                if problem["part"] == selected_issue
            ),
            None,
        )

        if matching_problem:
            st.markdown("##### Selected issue")
            st.error(
                f"**{matching_problem['part']}** — "
                f"{matching_problem['message']}"
            )


def process_pending_part_inspection() -> None:
    requested_part = st.session_state.get(
        "pending_inspection_part"
    )

    if not requested_part:
        return

    archive_bytes = st.session_state.get(
        "source_archive_bytes"
    )
    archive_name = st.session_state.get(
        "source_archive_name"
    )

    if not archive_bytes or not archive_name:
        st.session_state.pop(
            "pending_inspection_part",
            None,
        )
        st.error(
            "The original SolidWorks archive is no longer "
            "available. Run the audit again before inspecting "
            "a native part."
        )
        return

    try:
        with tempfile.TemporaryDirectory(
            prefix="metricguard_isolated_ui_"
        ) as temp_dir:
            archive_path = Path(temp_dir) / archive_name
            archive_path.write_bytes(archive_bytes)

            with st.spinner(
                f"Converting {requested_part} and calculating "
                "its volume with Zoo..."
            ):
                inspection = inspect_problem_part(
                    archive_path=archive_path,
                    requested_part=requested_part,
                    volume_unit="cm3",
                )

        st.session_state["isolated_part_inspection"] = (
            inspection.to_session_dict()
        )
        st.session_state.pop(
            "pending_inspection_part",
            None,
        )

        st.rerun()

    except Exception as exc:
        st.session_state.pop(
            "pending_inspection_part",
            None,
        )
        st.session_state.pop(
            "isolated_part_inspection",
            None,
        )

        st.error(
            f"Could not inspect {requested_part}."
        )
        st.exception(exc)

def render_findings(report: dict[str, Any]) -> None:
    findings = report.get("findings", [])

    critical_findings = [
        finding
        for finding in findings
        if finding.get("severity") == "critical"
    ]
    non_material_warnings = [
        finding
        for finding in findings
        if (
            finding.get("severity") == "warning"
            and finding.get("type") != "missing_material"
        )
    ]
    missing_material_findings = [
        finding
        for finding in findings
        if finding.get("type") == "missing_material"
    ]

    st.subheader("Detailed findings")

    if not (
        critical_findings
        or non_material_warnings
        or missing_material_findings
    ):
        st.success("No critical issues or warnings detected.")

    if critical_findings:
        st.markdown("### Critical issues")

        for finding in critical_findings:
            part = str(
                finding.get("part") or "Assembly"
            )
            anchor = f"problem-{make_anchor(part)}"

            st.markdown(
                (
                    f'<div id="{anchor}" '
                    'style="scroll-margin-top:1rem;"></div>'
                ),
                unsafe_allow_html=True,
            )

            with st.container(border=True):
                st.markdown(f"#### 🔴 {part}")
                st.error(
                    str(finding.get("message") or "")
                )

                details = {
                    key: value
                    for key, value in finding.items()
                    if key not in {
                        "severity",
                        "message",
                        "part",
                    }
                }

                if details:
                    st.json(details, expanded=False)

    if non_material_warnings:
        st.markdown("### Warnings")

        for finding in non_material_warnings:
            part = finding.get(
                "part",
                "Assembly",
            )
            st.warning(
                f"**{part}** — "
                f"{finding.get('message', '')}"
            )

    if missing_material_findings:
        st.warning(
            f"**{len(missing_material_findings)} native parts "
            "have no assigned material.**"
        )

        with st.expander(
            "Show parts with missing material"
        ):
            for finding in missing_material_findings:
                st.write(
                    f"- {finding.get('part', 'Unknown part')}"
                )

    info_findings = [
        finding
        for finding in findings
        if finding.get("severity") == "info"
    ]

    with st.expander("Informational findings"):
        if not info_findings:
            st.write("No informational findings.")

        for finding in info_findings:
            st.info(
                f"**{finding.get('part', 'Assembly')}** — "
                f"{finding.get('message', '')}"
            )


def render_native_analysis(
    report: dict[str, Any],
) -> None:
    native_analysis = report.get(
        "native_solidworks_analysis",
        [],
    )

    if not native_analysis:
        return

    st.subheader("Native SolidWorks analysis")

    unit_options = sorted(
        {
            part.get("unit_system") or "Unknown"
            for part in native_analysis
        }
    )

    selected_units = st.multiselect(
        "Filter by native unit system",
        options=unit_options,
        default=unit_options,
    )

    native_rows = []

    for part in native_analysis:
        unit_system = (
            part.get("unit_system") or "Unknown"
        )

        if unit_system not in selected_units:
            continue

        material_values = [
            material
            for material in part.get("materials", [])
            if (
                material
                and "не указан"
                not in material.casefold()
                and "not specified"
                not in material.casefold()
            )
        ]

        native_rows.append(
            {
                "Part": part.get("filename"),
                "Unit system": unit_system,
                "Linear unit": (
                    part.get("linear_unit")
                    or "Not decoded"
                ),
                "Material": (
                    ", ".join(material_values)
                    if material_values
                    else "Not assigned"
                ),
                "Source": (
                    part.get("unit_source")
                    or "Unknown"
                ),
            }
        )

    st.dataframe(
        native_rows,
        use_container_width=True,
        hide_index=True,
    )


def render_isolated_part_inspection(
    isolated_part: dict[str, Any],
) -> None:
    st.subheader(
        "Critical part inspection: "
        f"{isolated_part['source_filename']}"
    )

    model_col, details_col = st.columns(
        [0.72, 0.28],
        gap="large",
    )

    with model_col:
        render_gltf_viewer(
            model_bytes=isolated_part["model_bytes"],
            problem_parts=[],
            selected_part=None,
            isolated_part=None,
            height=480,
            standalone_part=True,
        )

    with details_col:
        volume_response = isolated_part[
            "volume_response"
        ]
        volume = volume_response.get("volume")
        volume_unit = isolated_part["volume_unit"]

        st.markdown("#### Zoo analysis")

        if volume is not None:
            st.metric(
                "Calculated volume",
                f"{float(volume):,.2f} {volume_unit}",
            )

        st.write("**Source format:** SLDPRT")
        st.write("**Conversion:** SLDPRT → glTF")

        with st.expander("Zoo operation details"):
            st.json(
                volume_response,
                expanded=False,
            )

        st.download_button(
            "Download isolated glTF",
            data=isolated_part["model_bytes"],
            file_name=(
                Path(
                    isolated_part["source_filename"]
                ).stem
                + ".gltf"
            ),
            mime="model/gltf+json",
            key="download-isolated-gltf",
            use_container_width=True,
        )

        if st.button(
            "Close inspection",
            key="close-isolated-inspection",
            use_container_width=True,
        ):
            st.session_state.pop(
                "isolated_part_inspection",
                None,
            )
            st.rerun()


def prepare_critical_part_models(
    archive_path: Path,
    report: dict[str, Any],
) -> list[dict[str, Any]]:
    models: list[dict[str, Any]] = []
    seen: set[str] = set()

    for problem in build_problem_parts(report):
        normalized = normalize_part_name(
            problem["part"]
        )

        if normalized in seen:
            continue

        seen.add(normalized)

        try:
            inspection = inspect_problem_part(
                archive_path=archive_path,
                requested_part=problem["part"],
                volume_unit="cm3",
            )

            inspection_data = (
                inspection.to_session_dict()
            )

            models.append(
                {
                    "part": problem["part"],
                    "normalized": normalized,
                    "anchor": problem["anchor"],
                    "model_bytes": inspection_data[
                        "model_bytes"
                    ],
                    "inspection": inspection_data,
                }
            )

        except Exception as exc:
            models.append(
                {
                    "part": problem["part"],
                    "normalized": normalized,
                    "anchor": problem["anchor"],
                    "error": str(exc),
                }
            )

    return models

st.set_page_config(
    page_title="BOM-MetricGuard",
    page_icon="🧭",
    layout="wide",
)

st.markdown(
    """
    <style>
        .st-key-assembly_viewer {
            position: sticky;
            top: 1rem;
            align-self: flex-start;
            z-index: 5;
        }

        .st-key-assembly_viewer iframe {
            border-radius: 14px;
        }

        @media (max-width: 900px) {
            .st-key-assembly_viewer {
                position: static;
            }
        }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("BOM-MetricGuard")
st.caption(
    "Upload a native SolidWorks RAR archive and an assembly STEP. "
    "The app checks native units, assigned materials, STEP metadata, "
    "and suspicious duplicate components."
)

archive = None
assembly_step = None
run_audit = False

process_pending_part_inspection()

report = st.session_state.get("audit_report")

left_col, right_col = st.columns(
    [0.36, 0.64],
    gap="large",
)

with left_col:
    if report:
        st.subheader("Audit summary")
        render_summary(report)

        problem_parts = build_problem_parts(report)
        render_problem_controls(problem_parts)
    else:
        st.subheader("Project input")

        archive = st.file_uploader(
            "Native SolidWorks archive",
            type=["rar"],
            help=(
                "RAR archive containing SLDPRT "
                "and SLDASM files."
            ),
            key="initial-archive-upload",
        )

        assembly_step = st.file_uploader(
            "Assembly STEP",
            type=["step", "stp"],
            help=(
                "Corresponding STEP export used for "
                "comparison and 3D visualization."
            ),
            key="initial-step-upload",
        )

        run_audit = st.button(
            "Run audit",
            type="primary",
            use_container_width=True,
            disabled=(
                archive is None
                or assembly_step is None
            ),
            key="initial-run-audit",
        )


with right_col:
    with st.container(key="assembly_viewer"):
        st.subheader("Assembly inspection")

        model_bytes = st.session_state.get(
            "model_bytes"
        )

        if model_bytes and report:
            render_gltf_viewer(
                model_bytes=model_bytes,
                problem_parts=build_problem_parts(report),
                selected_part=st.session_state.get(
                    "selected_problem_part"
                ),
                isolated_part=st.session_state.get(
                    "isolated_problem_part"
                ),
                critical_part_models=st.session_state.get(
                    "critical_part_models",
                    [],
                ),
            )
        else:
            st.info(
                "Upload both files and run the audit "
                "to generate the interactive assembly view."
            )

isolated_part = st.session_state.get(
    "isolated_part_inspection"
)
if isolated_part:
    st.divider()
    render_isolated_part_inspection(
        isolated_part
    )



if report:
    st.divider()

    render_findings(report)
    render_native_analysis(report)

    with st.expander("Raw report"):
        st.json(report)

        st.download_button(
            "Download JSON report",
            data=json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
            ),
            file_name="bom-metricguard-report.json",
            mime="application/json",
            key="download-report-json",
        )

    with st.expander(
        "Critical geometry debug",
        expanded=True,
    ):
        st.json(
            st.session_state.get(
                "critical_part_model_debug",
                [],
            )
        )

    model_bytes = st.session_state.get(
        "model_bytes"
    )

    if model_bytes:
        st.download_button(
            "Download glTF model",
            data=model_bytes,
            file_name="assembly.gltf",
            mime="model/gltf+json",
            key="download-assembly-gltf",
        )

    st.divider()
    st.subheader("Run another audit")

    rerun_archive = st.file_uploader(
        "Native SolidWorks archive",
        type=["rar"],
        help=(
            "RAR archive containing SLDPRT "
            "and SLDASM files."
        ),
        key="rerun-archive-upload",
    )

    rerun_step = st.file_uploader(
        "Assembly STEP",
        type=["step", "stp"],
        help=(
            "Corresponding STEP export used for "
            "comparison and 3D visualization."
        ),
        key="rerun-step-upload",
    )

    rerun_audit = st.button(
        "Run new audit",
        type="primary",
        use_container_width=True,
        disabled=(
            rerun_archive is None
            or rerun_step is None
        ),
        key="rerun-audit-button",
    )

    if rerun_audit:
        archive = rerun_archive
        assembly_step = rerun_step
        run_audit = True


if run_audit:
    assert archive is not None
    assert assembly_step is not None

    archive_bytes = archive.getvalue()
    step_bytes = assembly_step.getvalue()

    clear_audit_state()

    st.session_state["source_archive_name"] = (
        archive.name
    )
    st.session_state["source_archive_bytes"] = (
        archive_bytes
    )
    st.session_state["source_step_name"] = (
        assembly_step.name
    )
    st.session_state["source_step_bytes"] = (
        step_bytes
    )

    with tempfile.TemporaryDirectory(
        prefix="metricguard_streamlit_"
    ) as temp_dir:
        root = Path(temp_dir)

        archive_path = root / archive.name
        archive_path.write_bytes(
            archive_bytes
        )

        assembly_step_path = (
            root / assembly_step.name
        )
        assembly_step_path.write_bytes(
            step_bytes
        )

        try:
            with st.spinner(
                "Auditing CAD project..."
            ):
                new_report = audit_project(
                    rar_path=archive_path,
                    step_path=assembly_step_path,
                    part_step_paths=[],
                    materials_csv_path=None,
                )

            st.session_state["audit_report"] = (
                new_report
            )

            with st.spinner(
                "Preparing critical-part geometry..."
            ):
                critical_part_models = (
                    prepare_critical_part_models(
                        archive_path=archive_path,
                        report=new_report,
                    )
                )

            st.session_state["critical_part_models"] = (
                critical_part_models
            )

            st.session_state["critical_part_model_debug"] = [
                {
                    "part": item.get("part"),
                    "has_model": isinstance(
                        item.get("model_bytes"),
                        bytes,
                    ),
                    "error": item.get("error"),
                }
                for item in critical_part_models
            ]

        except Exception as exc:
            st.error("Audit failed.")
            st.exception(exc)

        else:
            model_output_path = root / "assembly.gltf"

            try:
                with st.spinner("Preparing 3D preview..."):
                    convert_step_to_gltf(
                        step_path=assembly_step_path,
                        output_path=model_output_path,
                    )

                st.session_state["model_bytes"] = (
                    model_output_path.read_bytes()
                )

                try:
                    inventory_path = (
                        root / "component_inventory.json"
                    )

                    inventory = write_component_inventory(
                        gltf_path=model_output_path,
                        output_path=inventory_path,
                    )

                    st.session_state[
                        "component_inventory"
                    ] = inventory

                except Exception as exc:
                    st.session_state[
                        "component_inventory"
                    ] = {
                        "error": str(exc),
                    }


            except Exception as exc:
                st.warning(
                    "Audit completed, but the "
                    "3D preview could not be generated."
                )
                st.exception(exc)
    st.rerun()