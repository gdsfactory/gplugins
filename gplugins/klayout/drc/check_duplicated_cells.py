from __future__ import annotations

from pathlib import Path

import gdsfactory as gf
from gdsfactory.component import Component


def _gds_cell_names(path: Path) -> list[str]:
    data = path.read_bytes()
    names: list[str] = []
    offset = 0
    while offset + 4 <= len(data):
        length = int.from_bytes(data[offset : offset + 2], "big")
        if length < 4:
            break
        if data[offset + 2] == 0x06:
            payload = data[offset + 4 : offset + length].rstrip(b"\x00")
            names.append(payload.decode("ascii", errors="replace").strip())
        offset += length
    return names


def check_duplicated_cells(gdspath: Path | str):
    """Reads a layout and checks for duplicated cells.

    Raises:
        ValueError: if the GDS contains duplicated cell names.

    Args:
        gdspath: path to GDS or Component
    """
    if isinstance(gdspath, Component):
        gdspath = gdspath.write_gds()
    path = Path(gdspath)
    names = _gds_cell_names(path)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        raise ValueError(f"Layout contains duplicated cells: {', '.join(duplicates)}")
    return gf.import_gds(path)
