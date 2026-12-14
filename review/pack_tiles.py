"""Bundle the 34 v4 meshes, sharing the common textures and duplicate mesh data."""

import argparse
import csv
import gzip
import hashlib
import json
import struct
from pathlib import Path

from records import CACHE

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "source", type=Path, help="Directory containing tile_index.csv and exports/"
)
source = parser.parse_args().source
missing = {f"{suit}{n}" for suit in "mpsz" for n in range(1, 8 if suit == "z" else 10)}
out = dict(
    asset={"version": "2.0"},
    scene=0,
    scenes=[{"nodes": []}],
    nodes=[],
    meshes=[],
    materials=[],
    bufferViews=[],
    accessors=[],
)
binary = bytearray()
views = {}
materials = {}


def add_view(view, data):
    start = view.get("byteOffset", 0)
    part = data[start : start + view["byteLength"]]
    key = (hashlib.sha256(part).digest(), view.get("byteStride"), view.get("target"))
    if key not in views:
        views[key] = len(out["bufferViews"])
        out["bufferViews"].append(dict(view, byteOffset=len(binary)))
        binary.extend(part)
        binary.extend(bytes(-len(binary) % 4))
    return views[key]


for row in csv.DictReader(
    (source / "tile_index.csv").read_text(encoding="utf-8-sig").splitlines()
):
    if row["id"] not in missing or row["file"] != f"exports/{row['id']}.glb":
        parser.error("Expected one exports/<id>.glb entry per tile")
    missing.remove(row["id"])
    raw = (source / row["file"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha256"] or raw[:4] != b"glTF":
        parser.error(f"Invalid model or checksum for {row['id']}")
    length = struct.unpack_from("<I", raw, 12)[0]
    doc = json.loads(raw[20 : 20 + length])
    data = raw[28 + length :]
    mapping = [add_view(view, data) for view in doc["bufferViews"]]
    for image in doc["images"]:
        image["bufferView"] = mapping[image["bufferView"]]
    for field in ("images", "textures", "samplers", "extensionsUsed"):
        if out.setdefault(field, doc[field]) != doc[field]:
            raise ValueError(f"Inconsistent {field}")
    for material in doc["materials"]:
        key = material["name"]
        if key not in materials:
            materials[key] = len(out["materials"])
            out["materials"].append(material)
        if out["materials"][materials[key]] != material:
            raise ValueError(f"Inconsistent material: {key}")

    offset = len(out["accessors"])
    for accessor in doc["accessors"]:
        accessor["bufferView"] = mapping[accessor["bufferView"]]
        out["accessors"].append(accessor)
    parent = dict(name=row["id"], children=[])
    out["scenes"][0]["nodes"].append(len(out["nodes"]))
    out["nodes"].append(parent)
    for node in doc["nodes"]:
        if set(node).difference({"name", "mesh", "extras"}):
            raise ValueError("Unexpected node transform or hierarchy")
        mesh = doc["meshes"][node["mesh"]]
        for primitive in mesh["primitives"]:
            primitive["indices"] += offset
            primitive["attributes"] = {
                k: v + offset for k, v in primitive["attributes"].items()
            }
            primitive["material"] = materials[
                doc["materials"][primitive["material"]]["name"]
            ]
        parent["children"].append(len(out["nodes"]))
        out["nodes"].append(
            dict(name=row["id"] + "_" + node["name"], mesh=len(out["meshes"]))
        )
        out["meshes"].append(mesh)

if missing:
    parser.error(f"Missing models: {sorted(missing)}")
out["buffers"] = [{"byteLength": len(binary)}]
metadata = json.dumps(out, separators=(",", ":")).encode()
metadata += b" " * (-len(metadata) % 4)
header = struct.pack(
    "<4sIII4s", b"glTF", 2, 28 + len(metadata) + len(binary), len(metadata), b"JSON"
)
packed = header + metadata + struct.pack("<I4s", len(binary), b"BIN\0") + binary
archive = gzip.compress(packed, compresslevel=4, mtime=0)
CACHE.mkdir(mode=0o700, parents=True, exist_ok=True)
(CACHE / "tiles-v4.glb.gz").write_bytes(archive)
print("34 models checked:", len(packed), "bytes, compressed:", len(archive))
