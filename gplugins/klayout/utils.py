"""Helpers for loading layouts with KLayout."""

from __future__ import annotations

import tempfile
from pathlib import Path

import gdsfactory as gf
import klayout.db as kdb
from gdsfactory.typings import ComponentOrPath


def component_or_path_to_layout(
    gdspath: ComponentOrPath,
) -> tuple[kdb.Layout, kdb.Cell]:
    """Return a KLayout layout and top cell for a GDS path or component."""
    if isinstance(gdspath, gf.Component):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "component.gds"
            gdspath.write_gds(gdspath=path, with_metadata=False)
            layout = kdb.Layout()
            layout.read(str(path))
        return layout, layout.top_cell()
    layout = kdb.Layout()
    layout.read(str(gdspath))
    return layout, layout.top_cell()
