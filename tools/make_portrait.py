"""Generate the CC0 portrait topology from MakeHuman's pinned base OBJ."""
import sys
from pathlib import Path

SOURCE = "https://raw.githubusercontent.com/makehumancommunity/makehuman/a8bc2d54ff0ac92e78ff71431b1023eda42bf482/makehuman/data/3dobjs/base.obj"


def export_head(source, destination):
    vertices, faces, group = [], [], None
    for line in Path(source).read_text().splitlines():
        bits = line.split()
        if not bits:
            continue
        if bits[0] == "v":
            vertices.append(tuple(map(float, bits[1:4])))
        elif bits[0] == "g":
            group = bits[1]
        elif bits[0] == "f" and group in ("body", "helper-l-eye", "helper-r-eye"):
            idx = [int(field.split("/")[0])-1 for field in bits[1:]]
            if min(vertices[i][1] for i in idx) >= 6.18:
                faces.extend((idx[0],idx[j],idx[j+1]) for j in range(1,len(idx)-1))
    sorted_ids = sorted({i for face in faces for i in face})
    remap = dict(zip(sorted_ids, range(1, len(sorted_ids)+1)))
    lines = ["# CC0-1.0; see assets/README.md"]
    lines += ["v %.5f %.5f %.5f" % vertices[i] for i in sorted_ids]
    lines += ["f %d %d %d" % tuple(remap[i] for i in face) for face in faces]
    Path(destination).write_text("\n".join(lines)+"\n", encoding="utf-8")


if __name__ == "__main__":
    export_head(*sys.argv[1:])
