# BOM-MetricGuard

BOM-MetricGuard is a CAD release-audit tool for SolidWorks assemblies.

It analyzes native SolidWorks files, compares their unit metadata with the exported STEP assembly, detects suspicious component issues, and provides an interactive 3D inspection workflow powered by Zoo APIs.

## Contributors: Ana Silkin & Sofiia Hodyna

## Demo

https://github.com/user-attachments/assets/83b1b730-38ea-464b-bb0b-e0b83c84c815



## Problem Statement & Value Proposition

### Industry context and human error

Heavy machinery and industrial-facility projects—such as steel mills, factories, process plants, and large structural assemblies—may contain thousands of manufactured components and purchased parts. These projects are often produced by large teams involving design engineers, subcontractors, suppliers, and multiple engineering disciplines.

This creates a persistent data-quality problem: native CAD files may be created from different templates, naming conventions, unit systems, and metadata standards.

#### The “inch virus”

A single part created from an Imperial SolidWorks template can introduce an IPS unit system into an otherwise metric assembly. The exported geometry may still look visually plausible, while physical properties and downstream calculations can become inconsistent.

#### Incomplete metadata

Under project pressure, engineers may omit or inconsistently enter attributes such as:

- material grade;
- ISO, DIN, GOST, or company standard;
- part number;
- description;
- naming convention;
- custom properties used by the bill of materials.

A visually correct model therefore does not guarantee that its engineering metadata is complete or internally consistent.

### Cost of error

Metadata and unit discrepancies found late in the engineering process can create serious downstream consequences.

#### Assembly mass distortion

Incorrect units, density, or material data can distort the reported mass of a large assembly. In industrial projects, even a small percentage error can represent a difference of tons.

Possible consequences include:

- incorrect structural-load calculations;
- invalid FEA/FEM assumptions;
- incorrect lifting and crane-selection calculations;
- unreliable transport and installation planning.

#### Procurement and supply-chain bottlenecks

Missing or ambiguous BOM metadata can result in:

- incorrect raw-material orders;
- repeated clarification with suppliers;
- inconsistent purchased components;
- fabrication delays;
- rework and change orders.

#### Slow manual verification

Manually checking thousands of components before drawing release can consume days or weeks of senior engineering time.

### Value proposition

BOM-MetricGuard turns hidden native-CAD metadata problems into a visual and actionable release-check workflow.

The current MVP helps an engineer:

- audit native SolidWorks part units and material assignments;
- compare native units with the exported STEP assembly unit;
- identify suspicious duplicate occurrences;
- automatically match critical native SolidWorks parts to assembly glTF components using scale-independent geometry signatures;
- locate critical parts in an interactive 3D assembly;
- ghost-isolate a problematic component;
- convert a critical native SLDPRT file to glTF through Zoo;
- calculate and display the isolated part volume through Zoo.


## Current MVP

The native SolidWorks archive is the primary audit source. The corresponding STEP file is a secondary representation used for export comparison and interactive visualization.

```text
Native SolidWorks RAR archive
+
Assembly STEP file
→ native metadata audit
→ native-versus-export unit comparison
→ duplicate-occurrence detection
→ STEP-to-glTF conversion
→ critical SLDPRT-to-glTF conversion
→ geometry-signature matching
→ interactive 3D problem localization
→ isolated native-part inspection and volume analysis
```

### Severity model

#### Critical

Critical findings indicate a possible geometry, scale, or physical-property risk.

Example:

```text
Native part unit: inch
Assembly STEP unit: mm
```

Critical parts support interactive 3D inspection.

#### Warning

Warnings indicate incomplete or suspicious metadata.

Examples:

- missing material assignments;
- suspicious duplicate occurrences.

Warnings remain visible in the detailed report but do not receive dedicated inspection controls in the current MVP.

## Why this solution

STEP exports can normalize or omit native metadata. A STEP model can look correct while hiding the fact that one or more source parts were created with a different unit system or incomplete properties.

For that reason, BOM-MetricGuard does not treat STEP as the only source of truth:

- the native SolidWorks archive provides the source-level audit data;
- the STEP assembly provides the exported assembly unit, component representation, and final geometry. BOM-MetricGuard never assumes that STEP PRODUCT order matches glTF node order. Low-confidence or ambiguous mappings are reported as unresolved rather than displayed as verified matches.;
- Zoo converts CAD geometry into web-viewable glTF and calculates geometric properties for isolated critical parts.

This combination allows the application to connect a source-level audit finding with the exported 3D assembly.

## How it works

1. The user uploads a RAR archive containing native SolidWorks files.
2. The user uploads the corresponding assembly STEP export.
3. The archive is extracted locally.
4. OpenSWX reads native part unit systems and configured material metadata.
5. The STEP parser reads the exported assembly unit and component names.
6. Native part units are compared with the STEP assembly unit.
7. Suspicious consecutive duplicate occurrences are reported.
8. Zoo converts the STEP assembly to glTF.
9. For every critical finding, BOM-MetricGuard locates the corresponding native SLDPRT file and converts it to glTF through Zoo.
10. The application calculates scale-independent geometry signatures for the isolated native part and the assembly component candidates.
11. Candidate components are ranked using bounding-box proportions and mesh-topology characteristics.
12. A component is accepted only when the match passes confidence and ambiguity checks.
13. Successfully matched critical components are highlighted in the Three.js viewer.
14. The engineer can locate, focus, or ghost-isolate the matched component.
15. The native SLDPRT can also be opened independently and analyzed for volume through Zoo.
## Zoo APIs used

### File Format API

Used for:

```text
STEP → glTF
SLDPRT → glTF
```

The STEP conversion powers the interactive Three.js assembly viewer.

The SLDPRT conversion lets the engineer inspect a critical native part independently from the full assembly.

### Volume API

Used to calculate the volume of an isolated SolidWorks part.

```text
Critical audit finding
→ locate matching SLDPRT in the archive
→ convert SLDPRT to glTF through Zoo
→ request volume through Zoo
→ display isolated geometry and volume result
```

Zoo is therefore part of the active engineering inspection workflow, rather than only a passive preview service.

## Architecture

```text
streamlit_app.py
├── critical-part geometry matching
│   ├── scale-independent bounding-box ratios
│   ├── mesh, vertex, and triangle comparisons
│   ├── confidence and ambiguity checks
│   └── Three.js component highlighting
│
├── backend/audit.py
│   ├── archive extraction
│   ├── STEP parsing
│   ├── OpenSWX native-file inspection
│   ├── duplicate checking
│   └── finding generation
│
├── backend/zoo_client.py
│   ├── STEP → glTF
│   ├── SLDPRT → glTF
│   └── volume calculation
│
├── backend/gltf_enricher.py
│   └── optional glTF hierarchy inventory and debugging helpers
│
└── backend/problem_part_service.py
    ├── finds the requested SLDPRT
    ├── converts it through Zoo
    └── requests its volume
```

## Limitations and MVP mitigations

### STEP is currently required

**Limitation:** The native audit and interactive visualization currently run as one workflow, so both the SolidWorks archive and STEP assembly are required.

**MVP mitigation:** The README and UI explicitly describe the archive as the primary audit source and STEP as the secondary export/visualization source.

**Planned solution:** Add a RAR-only mode for native auditing and make STEP optional.

### Geometry matching depends on the converted glTF hierarchy

**Limitation:** Zoo's STEP-to-glTF output does not preserve stable source SolidWorks identifiers. BOM-MetricGuard therefore matches critical native parts to assembly components using geometry signatures rather than filenames or STEP PRODUCT order.

**MVP mitigation:** The matcher compares scale-independent bounding-box proportions together with mesh, vertex, and triangle characteristics. It accepts a component only when the result passes confidence and ambiguity checks. Uncertain matches remain unresolved instead of highlighting the wrong geometry.

**Planned solution:** Extend candidate extraction for deeply nested subassemblies, add more rotation-invariant shape descriptors, support repeated identical occurrences, and combine geometry matching with a reconstructed STEP assembly-occurrence graph.

### OpenSWX uses a shared temporary output file

**Limitation:** The current custom `swx_dump` integration writes an intermediate stream to a shared `/tmp` location, which is fragile for concurrent sessions.

**MVP mitigation:** The Makeathon prototype is intended for a single local session.

**Planned solution:** Generate a unique temporary directory and output path per request, or change the parser to return data directly through stdout or a structured output file.

### Some legacy Toolbox files cannot be parsed

**Limitation:** Certain old SolidWorks Toolbox files are not supported by the current OpenSWX build.

**MVP mitigation:** These files are reported as informational findings rather than aborting the complete project audit.

**Planned solution:** Add parser fallbacks and clearer file-level compatibility reporting.

### Warning-level findings are not interactively inspected

**Limitation:** Only critical findings receive Locate, Ghost isolate, and Inspect part controls.

**MVP mitigation:** Warning findings remain available in the detailed report so that the engineer can review them without distracting from high-risk problems.

**Planned solution:** Add configurable project policies that can ignore, inspect, or promote selected warning categories.

### Large industrial archives are not yet cloud-native

**Limitation:** Real industrial SolidWorks projects may contain archives that are too large for a conventional browser upload or a single Streamlit process.

**MVP mitigation:** The prototype validates the workflow with a smaller representative assembly.

**Planned solution:** Upload large archives directly to object storage using multipart or resumable uploads, process them asynchronously in cloud workers, and return audit progress and results through a job-based API. This would avoid keeping multi-gigabyte archives in browser or application memory.

### The current prototype reports issues but does not repair source files

**Limitation:** BOM-MetricGuard currently detects and visualizes problems. It does not automatically rewrite native SolidWorks units, material properties, or BOM metadata.

**MVP mitigation:** The tool focuses on audit traceability and problem localization before release.

**Planned solution:** Add a reviewed remediation workflow that proposes corrections, requires engineer approval, and writes changes through supported CAD or PLM integrations.

## Installation

### Requirements

- Python 3.11 or a compatible version
- 7-Zip
- WSL
- custom OpenSWX `swx_dump` build
- Zoo API token

### Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/bom-metricguard.git
cd bom-metricguard
```

### Create the virtual environment

Windows Command Prompt or PowerShell:

```bash
cd backend
python -m venv venv
venv\Scripts\activate
cd ..
```

Git Bash:

```bash
source backend/venv/Scripts/activate
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Configure environment variables

Create a `.env` file in the project root:

```env
ZOO_API_TOKEN=your_zoo_api_token
```

### Configure OpenSWX

The current local MVP expects:

```text
/home/ana/openswx/build/asmbox/swx_dump
```

Update the OpenSWX path in the application configuration when using another WSL installation.

### Run the application

```bash
streamlit run streamlit_app.py
```

Open the local Streamlit URL shown in the terminal.

## Test data

The sample SolidWorks and STEP files are legacy engineering test assets created before the Makeathon. They are used only as input data for validating the newly developed BOM-MetricGuard workflow.

The application code, audit logic, Zoo API integration, and user interface were developed during the official Makeathon window.

## Future roadmap

### Unit, mass, and metadata automation

- calculate complete assembly mass using validated material and density data;
- detect abnormal density and physical-property values;
- propose unit normalization to metric standards;
- recalculate physical properties after an approved correction;
- use an AI-assisted workflow to identify missing fields, typos, and naming inconsistencies;
- compare material and standard names such as `Steel 45` and `St.45`;
- suggest property values using approved engineering catalogs.

These capabilities are roadmap items and are not part of the current MVP.

### CAD-agnostic cloud access

- move archive ingestion to resumable cloud object-storage uploads;
- process large files asynchronously;
- provide progress tracking and retryable jobs;
- allow procurement, quality, and project-management users to review audit results without a local SolidWorks installation;
- support additional native CAD formats where suitable parsers and Zoo conversions are available.

### Assembly constraint and kinematic audit

- identify under-constrained or floating components;
- detect unexpected remaining degrees of freedom;
- flag conditions that may cause assembly collapse or misalignment in downstream simulations.

### Collision, interference, and clearance checks

- detect volumetric intersections between static components;
- identify unintended interference fits;
- verify configurable minimum-clearance thresholds;
- check maintenance access and bolt-installation space.

### ERP and PLM integration

- connect audit results with systems such as SAP, Teamcenter, and Windchill;
- validate part numbers, materials, and standard fasteners against approved catalogs;
- check availability and stock status;
- create traceable engineering-review tasks.

### Additional improvements

- support recursive geometry matching inside nested subassemblies;
- detect and group multiple identical occurrences of the same native part;
- add stronger rotation-invariant geometry descriptors and matching confidence reports;
- reconstruct the STEP assembly-occurrence graph and combine it with geometry verification;
- allow project-specific severity policies;
- calculate Zoo surface area, mass, and center of mass;
- add HTML and PDF audit reports;
- add automated tests and CI;
- containerize the application and OpenSWX dependency;
- add authentication and multi-project audit history.

## License

This project is open source under the MIT License.
