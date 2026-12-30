import gdsfactory as gf
from gdsfactory.technology import LayerLevel, LogicalLayer

from gplugins.common.utils.geometry import layer_to_shapely_polygons


def test_mesh_preserves_subtracted_hole() -> None:
    component = gf.Component()
    component.add_polygon([(0, 0), (10, 0), (10, 10), (0, 10)], layer=(1, 0))
    component.add_polygon([(3, 3), (7, 3), (7, 7), (3, 7)], layer=(2, 0))
    level = LayerLevel(
        layer=LogicalLayer(layer=(1, 0)) - LogicalLayer(layer=(2, 0)),
        derived_layer=LogicalLayer(layer=(3, 0)),
        thickness=1,
        zmin=0,
    )
    geometry = layer_to_shapely_polygons(component, level, simplify_tol=0)
    assert geometry.area == 84
    assert len(geometry.interiors) == 1
