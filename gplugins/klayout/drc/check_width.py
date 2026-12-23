from __future__ import annotations

from pathlib import Path

import gdsfactory as gf
from gdsfactory.component import Component

from gplugins.common.utils.regions import component_layer_region
from gplugins.klayout.utils import component_or_path_to_component


def check_width(
    gdspath: Path | Component | str,
    layer: tuple[int, int] = (1, 0),
    min_width: float = 0.150,
    dbu: float = 1e3,
) -> int:
    """Reads layer from top cell and returns a number of edges violating min width.

    Args:
        gdspath: path to GDS or Component.
        layer: tuple (int, int).
        min_width: in um.
        dbu: database units (1000 um/nm).
    """
    component = component_or_path_to_component(gdspath)
    region = component_layer_region(component, layer)
    return len(region.width_check(round(min_width * dbu)))


def demo() -> None:
    from gdsfactory._gdsf import kernel

    a = kernel.Region([kernel.Polygon([(0, 0), (100, 0), (100, 1000), (0, 1000)])])
    b = kernel.Region([kernel.Polygon([(200, 0), (300, 0), (300, 1000), (200, 1000)])])
    c = kernel.Region([kernel.Polygon([(0, 0), (500, 0), (500, 500), (0, 500)])])
    print("c", c.width_check(200))

    # width check (w < 200 DBU)
    # simple version -> more options available for the complex variant of this method
    too_small = a.width_check(200)

    # space check (here: separation between a and b, s < 200 DBU)
    too_close = a.separation_check(b, 200)
    # NOTE: "too_small" and "too_close" are kernel.EdgePairs collections of error markers
    print("too_small is: ", too_small)
    print("too_close is: ", too_close)


if __name__ == "__main__":
    from gdsfactory.gpdk import LAYER

    w = 0.12
    c = gf.components.rectangle(size=(w, w), layer=LAYER.WG)
    r = check_width(c)
    print(r)
