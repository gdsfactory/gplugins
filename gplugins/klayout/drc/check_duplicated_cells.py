from __future__ import annotations

from pathlib import Path

import gdsfactory as gf
from gdsfactory.component import Component


def check_duplicated_cells(gdspath: Path | str):
    """Reads a layout and checks for duplicated cells.

    The gdsfactory reader raises if the layout contains duplicated cells.

    Args:
        gdspath: path to GDS or Component
    """
    if isinstance(gdspath, Component):
        gdspath = gdspath.write_gds()
    return gf.import_gds(gdspath)
