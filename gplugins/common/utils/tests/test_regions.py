import gdsfactory as gf
from gdsfactory.gpdk import LAYER, LAYER_STACK

from gplugins.common.utils.regions import component_layer_region


def test_component_layer_region_unions_overlapping_walks() -> None:
    component = gf.Component()
    component.add_polygon(
        [(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.WG
    )
    component.add_polygon(
        [(5, 5), (15, 5), (15, 15), (5, 15)], layer=LAYER.WG
    )
    region = component_layer_region(component, LAYER.WG)
    assert region.area() * component.kcl.dbu**2 == 175


def test_component_layer_region_preserves_holes() -> None:
    component = gf.Component()
    component.add_polygon(
        [(0, 0), (10, 0), (10, 10), (0, 10)],
        layer=LAYER.WG,
        holes=[[(2, 2), (2, 4), (4, 4), (4, 2)]],
    )
    region = component_layer_region(component, LAYER.WG)
    assert region.area() * component.kcl.dbu**2 == 96


def test_component_layer_region_evaluates_layer_level_expression() -> None:
    component = gf.Component()
    component.add_polygon(
        [(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.WG
    )
    component.add_polygon(
        [(0, 0), (2, 0), (2, 10), (0, 10)], layer=LAYER.SHALLOW_ETCH
    )
    component.add_polygon(
        [(8, 0), (10, 0), (10, 10), (8, 10)], layer=LAYER.DEEP_ETCH
    )
    region = component_layer_region(component, LAYER_STACK.layers["core"])
    assert region.area() * component.kcl.dbu**2 == 60
