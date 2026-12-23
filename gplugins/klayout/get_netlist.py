"""Extract netlists from GDS layouts with KLayout."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import gdsfactory as gf
import klayout.db as kdb
from gdsfactory.typings import PathType


def _klayout_connectivity(klayout_tech_path: PathType) -> list[tuple[str, str, str]]:
    tech = kdb.Technology()
    tech.load(str(klayout_tech_path))
    connections = []
    for connectivity in tech.component("connectivity").each():
        for connection in connectivity.each_connection():
            connections.append(
                (connection.layer_a(), connection.via_layer(), connection.layer_b())
            )
    return connections


def get_l2n(
    gdspath: PathType,
    klayout_tech_path: PathType | None = None,
    include_labels: bool = True,
) -> kdb.LayoutToNetlist:
    """Get the layout to netlist object from a given GDS and klayout technology file.

    Args:
        gdspath: Path to the GDS file.
        klayout_tech_path: Path to the klayout technology file.
        include_labels: Whether to include labels in the netlist connected as individual nets.

    Returns:
        kdb.LayoutToNetlist: The layout to netlist object.

    """
    layout = kdb.Layout()
    layout.read(str(gdspath))
    top = layout.top_cell()
    layer_indexes = list(layout.layer_indexes())
    iterator = kdb.RecursiveShapeIterator(layout, top, layer_indexes)
    l2n = kdb.LayoutToNetlist(iterator)
    l2n.threads = max(1, os.cpu_count() or 1)

    technology = gf.get_technology()
    reversed_layer_map: dict[tuple[int, int], set[str]] = {}
    for name, layer_spec in technology.layers.items():
        pair = gf.get_layer_tuple(layer_spec)
        reversed_layer_map[pair] = reversed_layer_map.get(pair, set()) | {name}

    if klayout_tech_path and Path(klayout_tech_path).exists():
        layer_connection_iter = _klayout_connectivity(klayout_tech_path)
    else:
        layer_connection_iter = [tuple(conn) for conn in technology.connectivity]
    correct_layer_names = {
        name for connection in layer_connection_iter for name in connection
    }

    for l_idx in layer_indexes:
        info = layout.get_info(l_idx)
        names = reversed_layer_map.get((info.layer, info.datatype))
        if not names:
            same_name_as_in_connections = f"layer_{info.layer}_{info.datatype}"
        else:
            same_name_as_in_connections = next(
                (name for name in names if name in correct_layer_names),
                sorted(names)[0],
            )
        l2n.connect(l2n.make_layer(l_idx, same_name_as_in_connections))
        if include_labels:
            texts = kdb.Texts(top.begin_shapes_rec(l_idx))
            if len(texts):
                l2n.connect(
                    l2n.make_layer(
                        l_idx, f"{same_name_as_in_connections}_LABELS"
                    ),
                    texts,
                )

    for layer_a_name, layer_via_name, layer_b_name in layer_connection_iter:
        layer_a = l2n.layer_by_name(layer_a_name)
        layer_via = l2n.layer_by_name(layer_via_name)
        layer_b = l2n.layer_by_name(layer_b_name)
        if layer_a and layer_via:
            l2n.connect(layer_a, layer_via)
        if layer_b and layer_via:
            l2n.connect(layer_via, layer_b)

    l2n.extract_netlist()
    return l2n


def get_netlist(
    gdspath: PathType,
    **kwargs: Any,
) -> kdb.Netlist:
    """Returns the SPICE netlist from a given GDS and klayout technology file.

    Args:
        gdspath: Path to the GDS file.
        kwargs: kwargs for get_l2n

    Returns:
        kdb.Netlist: The SPICE netlist of the GDS file.
    """
    l2n = get_l2n(gdspath=gdspath, **kwargs)
    netlist = l2n.netlist()
    return netlist.dup()


if __name__ == "__main__":
    from gplugins.klayout.samples import pads_correct

    c = pads_correct()
    gdspath = c.write_gds()
    c.show()

    l2n = get_l2n(gdspath)
    l2n.write_l2n(str(Path("pads_correct.txt")))
