import sys
import json
from step_parser import parse_step_file
from zoo_client import get_file_volume, get_file_mass

# Rough conversion factors to millimeters, for the "what if uncorrected" demo.
# (In the real app, use the Zoo Unit API for this instead of hardcoding.)
TO_MM = {
    "MILLI.METRE": 1.0,
    "METRE": 1000.0,
    "INCH": 25.4,
    "FOOT": 304.8,
}


def check_files(filepaths: list[str], material_density: float = 7850.0):
    results = []

    print("Reading declared units + fetching mass/volume for each file...\n")
    for path in filepaths:
        info = parse_step_file(path)
        try:
            vol = get_file_volume(path, "step")
            mass = get_file_mass(path, "step", material_density=material_density)
        except Exception as e:
            print(f"  [WARN] Zoo API call failed for {path}: {e}")
            vol, mass = None, None

        results.append({
            "filename": path,
            "declared_unit": info.length_unit,
            "part_count": len(set(info.part_names)),
            "volume_cm3": vol.get("volume") if vol else None,
            "mass_kg": mass.get("mass") if mass else None,
        })

        print(f"  {path}")
        print(f"    unit: {info.length_unit}")
        print(f"    parts: {len(set(info.part_names))}")
        if vol:
            print(f"    volume: {vol.get('volume'):.2f} cm3")
        if mass:
            print(f"    mass: {mass.get('mass'):.2f} kg")
        print()

    # --- Compare declared units across files ---
    units_seen = {r["declared_unit"] for r in results if r["declared_unit"]}

    print("=" * 50)
    if len(units_seen) <= 1:
        print(f"✅ OK — all files declare the same unit: {units_seen}")
    else:
        print(f"⚠️  MISMATCH DETECTED — files use different declared units: {units_seen}")
        print()
        print("Affected files:")
        for r in results:
            print(f"  - {r['filename']}: {r['declared_unit']}")

        print()
        print("Impact if left uncorrected (treating raw numbers as if same unit):")
        for r in results:
            if r["declared_unit"] not in TO_MM:
                continue
            scale_error = (TO_MM.get(r["declared_unit"], 1.0)) ** 3  # volume scales cubically
            print(
                f"  - {r['filename']}: mass would be off by a factor of "
                f"~{scale_error:.1f}x if its unit is silently assumed to be mm"
            )

    return results


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: py unit_checker.py file1.STEP file2.STEP [...]")
        sys.exit(1)

    files = sys.argv[1:]
    check_files(files)