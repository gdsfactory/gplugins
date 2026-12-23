from __future__ import annotations

from gdsfactory._gdsf import kernel
from gdsfactory.typings import ComponentOrPath

from gplugins.common.utils.regions import component_layer_region, edge_pairs_area
from gplugins.klayout.utils import component_or_path_to_component


def check_inclusion(
    gdspath: ComponentOrPath,
    layer_in: tuple[int, int] = (1, 0),
    layer_out: tuple[int, int] = (2, 0),
    min_inclusion: float = 0.150,
    dbu: float = 1e3,
    ignore_angle_deg: int = 80,
    whole_edges: bool = False,
    metrics: str = "Square",
    min_projection: None = None,
    max_projection: None = None,
) -> int:
    """Reads layer from top cell and returns a the area that violates min inclusion if 0 no area violates exclusion.

    Args:
        gdspath: path to GDS.
        layer_in: tuple.
        layer_out: tuple.
        min_inclusion: in um.
        dbu: database units (1000 um/nm).
        ignore_angle_deg: The angle above which no check is performed.
        whole_edges: If true, deliver the whole edges.
        metrics: Specify the metrics type.
        min_projection: lower threshold of the projected length of one edge onto another.
        max_projection: upper limit of the projected length of one edge onto another.

    """
    component = component_or_path_to_component(gdspath)
    a = component_layer_region(component, layer_in)
    b = component_layer_region(component, layer_out)

    valid_metrics = {
        "Square": kernel.Metrics.Square,
        "Euclidean": kernel.Metrics.Euclidian,
    }
    if metrics not in valid_metrics:
        raise ValueError(f"metrics = {metrics!r} not in {list(valid_metrics)}")

    d = b.inside_check(
        a,
        round(min_inclusion * dbu),
        whole_edges,
        valid_metrics[metrics],
        ignore_angle_deg,
        min_projection,
        max_projection,
    )
    return edge_pairs_area(d)


if __name__ == "__main__":
    import gdsfactory as gf

    w1 = 0.5
    inclusion = 0.1
    w2 = w1 - inclusion
    min_inclusion = 0.11
    c = gf.Component()
    r1 = c << gf.components.rectangle(size=(w1, w1), layer=(1, 0))
    r2 = c << gf.components.rectangle(size=(w2, w2), layer=(2, 0))
    r1.x = 0
    r1.y = 0
    r2.x = 0
    r2.y = 0
    print(check_inclusion(c, min_inclusion=min_inclusion))
