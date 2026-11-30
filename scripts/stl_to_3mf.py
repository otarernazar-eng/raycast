"""Convert STL files in Downloads/DJI_Mini2_Clip and models/ to 3MF for Bambu Studio."""

from __future__ import annotations

import struct
import zipfile
from pathlib import Path


def stl_to_3mf(stl_path: Path, out_3mf: Path) -> None:
    data = stl_path.read_bytes()
    n = struct.unpack("<I", data[80:84])[0]
    verts: dict[tuple[float, float, float], int] = {}
    vlist: list[tuple[float, float, float]] = []
    tris: list[tuple[int, int, int]] = []
    off = 84
    for _ in range(n):
        vals = struct.unpack("<12fH", data[off : off + 50])
        off += 50
        idx = []
        for k in (3, 6, 9):
            key = (round(vals[k], 4), round(vals[k + 1], 4), round(vals[k + 2], 4))
            if key not in verts:
                verts[key] = len(vlist)
                vlist.append(key)
            idx.append(verts[key])
        tris.append((idx[0], idx[1], idx[2]))

    v_xml = "\n".join(f'          <vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in vlist)
    t_xml = "\n".join(f'          <triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    model_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">\n'
        '  <metadata name="Application">SafeTrip-CAD</metadata>\n'
        "  <resources>\n"
        '    <object id="1" type="model">\n'
        "      <mesh>\n"
        "        <vertices>\n"
        f"{v_xml}\n"
        "        </vertices>\n"
        "        <triangles>\n"
        f"{t_xml}\n"
        "        </triangles>\n"
        "      </mesh>\n"
        "    </object>\n"
        "  </resources>\n"
        "  <build>\n"
        '    <item objectid="1" printable="1"/>\n'
        "  </build>\n"
        "</model>\n"
    )
    ct_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
        '  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
        '  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
        "</Types>\n"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        '  <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2015/02/3dmodel"/>\n'
        "</Relationships>\n"
    )
    with zipfile.ZipFile(out_3mf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", ct_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("3D/3dmodel.model", model_xml)

    # Also write Wavefront OBJ as universal fallback
    obj_lines = [f"v {x} {y} {z}" for x, y, z in vlist] + [
        f"f {a + 1} {b + 1} {c + 1}" for a, b, c in tris
    ]
    out_3mf.with_suffix(".obj").write_text("\n".join(obj_lines) + "\n", encoding="utf-8")


def main() -> None:
    for folder in (Path("models"), Path(r"C:\Users\user\Downloads\DJI_Mini2_Clip")):
        if not folder.exists():
            continue
        for stl in folder.glob("*.stl"):
            stl_to_3mf(stl, stl.with_suffix(".3mf"))
        print(folder, "->", [p.name for p in sorted(folder.glob("*.3mf"))])


if __name__ == "__main__":
    main()
