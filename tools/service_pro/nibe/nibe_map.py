#!/usr/bin/env python3
"""Build the F1345 register file for the Service Pro NIBE view.

The register definitions come from the python `nibe` package by yozik04
(LGPL-3.0). The converter reads its wheel or an unpacked copy, so the tables
stay out of this repository:

    python3 -m pip download --no-deps nibe==2.25.0 -d .
    python3 nibe_map.py nibe-2.25.0-py3-none-any.whl nibe_f1345.json

Minimum, maximum and default values in the tables are raw register values.
Titles from related models are kept as name candidates for registers that the
F1345 table leaves out.
"""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path

MODEL = "f1345"
# Tables that share the 40000–49999 numbering of the F series.
RELATED = ("f1155_f1255", "f1145_f1245", "f1355", "f370_f372_f470", "f730", "f750",
           "smo20", "smo40", "vvm225_vvm320_vvm325", "vvm310_vvm500")
KEEP = ("title", "info", "unit", "size", "factor", "min", "max", "default", "write", "mappings")
SIZES = {"u8", "s8", "u16", "s16", "u32", "s32"}


def _tables(source: Path) -> tuple[dict[str, dict], str, str]:
    """Model tables, package version and license text from a wheel or a directory."""
    names = (MODEL, *RELATED)
    if source.is_file():
        with zipfile.ZipFile(source) as z:
            files = z.namelist()

            def read(name):
                return z.read(name).decode("utf-8")

            meta = next((f for f in files if f.endswith(".dist-info/METADATA")), None)
            lic = next((f for f in files if re.search(r"\.dist-info/(licenses/)?LICENSE", f)), None)
            tables = {n: json.loads(read(f"nibe/data/{n}.json")) for n in names if f"nibe/data/{n}.json" in files}
            version = re.search(r"^Version: (\S+)", read(meta), re.M)[1] if meta else "?"
            license_text = read(lic) if lic else ""
    else:
        data = source / "nibe" / "data"
        tables = {n: json.loads((data / f"{n}.json").read_text(encoding="utf-8"))
                  for n in names if (data / f"{n}.json").is_file()}
        metas = sorted(source.glob("nibe-*.dist-info/METADATA"))
        version = re.search(r"^Version: (\S+)", metas[0].read_text(encoding="utf-8"), re.M)[1] if metas else "?"
        lics = sorted(source.glob("nibe-*.dist-info/**/LICENSE*"))
        license_text = lics[0].read_text(encoding="utf-8") if lics else ""
    if MODEL not in tables:
        raise ValueError(f"nibe/data/{MODEL}.json puuttuu lähteestä {source}")
    return tables, version, license_text


def _number(v):
    return int(v) if isinstance(v, float) and v.is_integer() else v


def convert(source: Path) -> tuple[dict, str]:
    tables, version, license_text = _tables(source)
    registers = {}
    for key, entry in tables[MODEL].items():
        reg = int(key)
        if not 40000 <= reg <= 49999 or entry.get("size") not in SIZES:
            raise ValueError(f"Odottamaton rekisteri {key}: {entry.get('size')}")
        item = {k: _number(entry[k]) for k in KEEP if k in entry}
        item["factor"] = int(entry.get("factor") or 1)
        if item.get("write") and not all(isinstance(item.get(k), int) for k in ("min", "max")):
            item["write"] = False  # no raw range, so never offered for writing
        registers[str(reg)] = item
    candidates: dict[str, list] = {}
    for model in RELATED:
        for key, entry in tables.get(model, {}).items():
            if key in registers or not key.isdigit() or not 30000 <= int(key) <= 49999:
                continue
            candidates.setdefault(key, []).append(
                {"model": model.upper().replace("_", "/"), "title": entry.get("title", ""),
                 "unit": entry.get("unit", ""), "factor": int(entry.get("factor") or 1)})
    doc = {"model": "F1345", "source": f"nibe {version} nibe/data/{MODEL}.json",
           "license": "LGPL-3.0 (yozik04/nibe)", "registers": registers,
           "candidates": dict(sorted(candidates.items(), key=lambda x: int(x[0])))}
    return doc, license_text


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("source", type=Path, help="nibe wheel or unpacked package directory")
    p.add_argument("output", type=Path)
    args = p.parse_args()
    doc, license_text = convert(args.source)
    args.output.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    if license_text:
        args.output.with_name("nibe_map_LICENSE.txt").write_text(license_text, encoding="utf-8")
    writable = sum(1 for v in doc["registers"].values() if v.get("write"))
    print(f"{args.output}: {len(doc['registers'])} rekisteriä, {writable} kirjoitettavaa, "
          f"{len(doc['candidates'])} nimiehdokasta, {doc['source']}")


if __name__ == "__main__":
    main()
