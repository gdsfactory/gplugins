from __future__ import annotations

from gdsfactory._gdsf import kernel
from gdsfactory.typings import ComponentOrPath

from gplugins.common.utils.regions import component_layer_region, edge_pairs_area
from gplugins.klayout.utils import component_or_path_to_component


def check_space(
    gdspath: ComponentOrPath,
    layer: tuple[int, int] = (1, 0),
    min_space: float = 0.150,
    dbu: float = 1e3,
    ignore_angle_deg: int = 80,
    whole_edges: bool = False,
    metrics: str = "Square",
    min_projection: None = None,
    max_projection: None = None,
) -> int:
    """Reads layer from top cell and returns the area that violates min space.

    If "whole_edges" is true, the resulting EdgePairs collection will receive the whole edges which contribute in the space check.

    "metrics" can be one of the constants Euclidean, Square or Projection. See there for a description of these constants.
    Use nil for this value to select the default (Euclidean metrics).

    "ignore_angle" specifies the angle limit of two edges. If two edges form an angle equal or above the given value,
    they will not contribute in the check. Setting this value to 90 (the default) will exclude edges with an angle of
    90 degree or more from the check. Use nil for this value to select the default.

    "min_projection" and "max_projection" allow selecting edges by their projected value upon each other.
    It is sufficient if the projection of one edge on the other matches the specified condition. The projected length
    must be larger or equal to "min_projection" and less than "max_projection". If you don't want to specify one limit,
    pass nil to the respective value.

    Args:
        gdspath: path to GDS or Component.
        layer: tuple.
        min_space: in um.
        dbu: database units (1000 um/nm).
        ignore_angle_deg: The angle above which no check is performed.
        other: The other region against which to check.
        whole_edges: If true, deliver the whole edges.
        metrics: Specify the metrics type 'Euclidean, square'.
        min_projection: lower threshold of the projected length of one edge onto another.
        max_projection: upper limit of the projected length of one edge onto another.

    """
    component = component_or_path_to_component(gdspath)
    region = component_layer_region(component, layer)

    valid_metrics = {
        "Square": kernel.Metrics.Square,
        "Euclidean": kernel.Metrics.Euclidian,
    }
    if metrics not in valid_metrics:
        raise ValueError(f"metrics = {metrics!r} not in {list(valid_metrics)}")

    d = region.space_check(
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
    from gdsfactory.gpdk import LAYER

    space = 0.12
    min_space = 0.1
    dbu = 1000
    layer = LAYER.WG
    gdspath = gf.components.straight_array(spacing=space)
    print(check_space(gdspath, layer=layer, min_space=min_space, dbu=dbu))
