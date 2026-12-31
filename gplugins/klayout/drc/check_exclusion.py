from __future__ import annotations

from gdsfactory._gdsf import kernel
from gdsfactory.typings import ComponentOrPath

from gplugins.common.utils.regions import component_layer_region, edge_pairs_area
from gplugins.klayout.utils import component_or_path_to_component


def check_exclusion(
    gdspath: ComponentOrPath,
    layer1: tuple[int, int] = (1, 0),
    layer2: tuple[int, int] = (2, 0),
    min_space: float = 0.150,
    dbu: float = 1e3,
    ignore_angle_deg: int = 80,
    whole_edges: bool = False,
    metrics: str = "Square",
    min_projection: None = None,
    max_projection: None = None,
) -> int:
    """Reads layer from top cell and returns a the area that violates min exclusion if 0 no area violates exclusion.

    Args:
        gdspath: path to GDS.
        layer1: tuple.
        layer2: tuple.
        min_space: in um.
        dbu: database units (1000 um/nm).
        ignore_angle_deg: The angle above which no check is performed.
        whole_edges: If true, deliver the whole edges.
        metrics: Specify the metrics type.
        min_projection: lower threshold of the projected length of one edge onto another.
        max_projection: upper limit of the projected length of one edge onto another.

    """
    component = component_or_path_to_component(gdspath)
    a = component_layer_region(component, layer1)
    b = component_layer_region(component, layer2)

    valid_metrics = {
        "Square": kernel.Metrics.Square,
        "Euclidean": kernel.Metrics.Euclidian,
    }
    if metrics not in valid_metrics:
        raise ValueError(f"metrics = {metrics!r} not in {list(valid_metrics)}")

    d = a.separation_check(
        b,
        round(min_space * dbu),
        whole_edges,
        valid_metrics[metrics],
        ignore_angle_deg,
        min_projection,
        max_projection,
    )
    return edge_pairs_area(d)


if __name__ == "__main__":
    import gdsfactory as gf

    w = 0.5
    space = 0.1
    c = gf.Component()
    r1 = c << gf.components.rectangle(size=(w, w), layer=(1, 0))
    r2 = c << gf.components.rectangle(size=(w, w), layer=(2, 0))
    r1.xmax = 0
    r2.xmin = space
    print(check_exclusion(c))
