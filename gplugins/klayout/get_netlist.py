"""Extract netlists from GDS layouts with gdsfactory."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import gdsfactory as gf
from gdsfactory.typings import PathType

from gplugins.klayout.netlist import LayoutToNetlist, Netlist, extract_netlist


def get_l2n(
    gdspath: PathType,
    klayout_tech_path: PathType | None = None,
    include_labels: bool = True,
) -> LayoutToNetlist:
    """Get the layout-to-netlist object from a given GDS.

    Args:
        gdspath: Path to the GDS file.
        klayout_tech_path: Accepted for compatibility; connectivity comes from the active gdsfactory technology.
        include_labels: Whether to include labels in the netlist connected as individual nets.

    Returns:
        LayoutToNetlist: The layout-to-netlist object.
    """
    component = gf.import_gds(gdspath)
    return LayoutToNetlist(extract_netlist(component, include_labels=include_labels))


def get_netlist(
    gdspath: PathType,
    **kwargs: Any,
) -> Netlist:
    """Returns the netlist from a given GDS.

    Args:
        gdspath: Path to the GDS file.
        kwargs: kwargs for get_l2n

    Returns:
        Netlist: The netlist of the GDS file.
    """
    l2n = get_l2n(gdspath=gdspath, **kwargs)
    return l2n.netlist().dup()


if __name__ == "__main__":
    from gplugins.klayout.samples import pads_correct

    c = pads_correct()
    gdspath = c.write_gds()
    c.show()

    l2n = get_l2n(gdspath)
    l2n.write_l2n(str(Path("pads_correct.txt")))
