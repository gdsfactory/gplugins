"""Create per-port copies of polygons for capacitance simulations."""

from __future__ import annotations

import gdsfactory as gf
from gdsfactory import Component
from gdsfactory._gdsf import kernel
from gdsfactory.technology import LayerLevel, LayerStack, LogicalLayer
from gdsfactory.typings import Port

from gplugins.common.utils.layer_stack import (
    replace_layer_level,
    replace_layer_stack,
    resolve_layer_tuple,
)


def get_component_layer_stack(
    component: Component,
    layer_stack: LayerStack,
) -> LayerStack:
    """Returns a new layer_stack only with layers that appear in the provided component.

    Arguments:
        component: to process.
        layer_stack: to process.

    Returns:
        new_layer_stack: without layers that do not appear in component.
    """
    layers_present = {tuple(layer) for layer in component.layers}
    layernames_dict = layer_stack.get_layer_to_layername()
    layernames_present = set()
    for key, names in layernames_dict.items():
        try:
            key_tuple = resolve_layer_tuple(key)
        except (KeyError, TypeError, ValueError):
            continue
        if key_tuple in layers_present:
            layernames_present.update(names)

    return replace_layer_stack(
        layer_stack,
        remove=[
            key for key in layer_stack.layers.keys() if key not in layernames_present
        ],
    )


def compare_layerlevel_and_port_layers(layer_level: LayerLevel, port: Port) -> bool:
    """Compare the layer information between a :class:`~LayerLevel` and a :class:`~Port`.

    Note:
        If ``layer_level.layer`` is :class:`~LogicalLayer`, ``layer_level.layer`` is used.
        If ``layer_level.layer`` is :class:`~DerivedLayer`, ``layer_level.derived_layer`` is used.

    Args:
        layer_level: The LayerLevel object containing layer information
        port: The Port object containing layer information

    Returns:
        bool: True if the layer and datatype match between both objects
    """
    try:
        return resolve_layer_tuple(layer_level) == tuple(port.layer)
    except (KeyError, TypeError, ValueError):
        return False


def _polygon_touches_port(
    polygon: list[tuple[float, float]],
    port: Port,
    dbu: float,
) -> bool:
    """Return whether a polygon, expanded by three database units, covers the port."""
    points = [
        (round(point[0] / dbu), round(point[1] / dbu)) for point in polygon
    ]
    if len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    if len(points) < 3:
        return False
    region = kernel.Region([kernel.Polygon(points)]).sized(3)
    return (
        region.point_in_region(
            (round(port.center[0] / dbu), round(port.center[1] / dbu))
        )
        != kernel.PointLocation.Outside
    )


def get_component_with_net_layers(
    component: Component,
    layer_stack: LayerStack,
    port_names: list[str],
    delimiter: str = "#",
    new_layers_init: tuple[int, int] = (10010, 0),
    add_to_layerstack: bool = True,
) -> Component:
    """Returns a component where polygons touching a port are put on new logical layers.

    Uses port's layer attribute to decide which polygons need to be renamed.
    New layers are named "layername{delimiter}portname".

    Args:
        component: to process.
        layer_stack: to process.
        port_names: list of port_names to process into new layers.
        delimiter: the new layer created is called "layername{delimiter}portname".
        new_layers_init: initial layer number for the temporary new layers.
        add_to_layerstack: True by default, but can be set to False to disable parsing of the layerstack.
    """
    net_component = component.copy()

    for i, port_name in enumerate(port_names):
        port = component.ports[port_name]
        port_layer = tuple(port.layer)
        polygons = list(
            net_component.extract(layers=(port_layer,))
            .get_polygons(by="tuple")
            .get(port_layer, [])
        )
        net_component.remove_layers(layers=(port_layer,), recursive=False)
        layerlevels_touching_port = [
            level
            for level in layer_stack.layers.values()
            if compare_layerlevel_and_port_layers(level, port)
        ]
        for polygon in polygons:
            points = [tuple(point) for point in polygon]
            if len(points) > 1 and points[0] == points[-1]:
                points = points[:-1]
            if _polygon_touches_port(points, port, component.kcl.dbu):
                for j, old_layerlevel in enumerate(layerlevels_touching_port):
                    new_layer_number = (
                        new_layers_init[0] + i,
                        new_layers_init[1] + j,
                    )
                    if add_to_layerstack:
                        name = f"{old_layerlevel.name}{delimiter}{port_name}"
                        if name not in layer_stack.layers:
                            layer_stack.layers[name] = replace_layer_level(
                                old_layerlevel,
                                layer=LogicalLayer(layer=new_layer_number),
                                name=name,
                                mesh_order=old_layerlevel.mesh_order - 1,
                            )
                    net_component.add_polygon(points, layer=new_layer_number)
            else:
                net_component.add_polygon(points, layer=port_layer)

    net_component.name = f"{component.name}_net_layers"
    return net_component
