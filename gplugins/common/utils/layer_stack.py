"""Helpers for gdsfactory 10 layer stacks and levels."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

import gdsfactory as gf
from gdsfactory.technology import LayerLevel, LayerStack, LogicalLayer


def layer_level_kwargs(level: LayerLevel) -> dict[str, Any]:
    """Return the constructor arguments that recreate a layer level."""
    kwargs: dict[str, Any] = {
        "layer": level.layer,
        "thickness": level.thickness,
        "zmin": level.zmin,
        "mesh_order": level.mesh_order,
        "sidewall_angle": level.sidewall_angle,
        "background": level.background,
    }
    if level.name is not None:
        kwargs["name"] = level.name
    if level.material is not None:
        kwargs["material"] = level.material
    if level.derived_layer is not None:
        kwargs["derived_layer"] = level.derived_layer
    if level.background_exclude_layers:
        kwargs["background_exclude_layers"] = list(level.background_exclude_layers)
    if level.info is not None:
        kwargs["info"] = level.info
    return kwargs


def replace_layer_level(level: LayerLevel, **updates: Any) -> LayerLevel:
    """Return a copy of a layer level with fields replaced."""
    kwargs = layer_level_kwargs(level)
    kwargs.update(updates)
    for key in (
        "name",
        "material",
        "derived_layer",
        "info",
        "background_exclude_layers",
    ):
        if kwargs.get(key) is None:
            kwargs.pop(key, None)
    return LayerLevel(**kwargs)


def replace_layer_stack(
    layer_stack: LayerStack,
    *,
    add: Mapping[str, LayerLevel] | None = None,
    remove: Iterable[str] = (),
) -> LayerStack:
    """Return a layer stack with levels added and removed."""
    layers = dict(layer_stack.layers.items())
    for name in remove:
        layers.pop(name, None)
    if add:
        layers.update(add)
    return LayerStack(layers=layers)


def resolve_layer_tuple(layer: object) -> tuple[int, int]:
    """Resolve a layer spec, logical layer, level or serialized layer to a pair."""
    if isinstance(layer, LayerLevel):
        layer = layer.derived_layer if layer.derived_layer is not None else layer.layer
    if isinstance(layer, LogicalLayer):
        layer = layer.layer
    while isinstance(layer, Mapping) and "layer" in layer:
        layer = layer["layer"]
    if (
        isinstance(layer, (list, tuple))
        and len(layer) == 2
        and all(isinstance(value, int) for value in layer)
    ):
        return int(layer[0]), int(layer[1])
    return tuple(gf.get_layer_tuple(layer))


def component_with_derived_layers(
    component: gf.Component, layer_stack: LayerStack
) -> gf.Component:
    """Return a component holding each layer stack level on its output layer.

    Evaluates logical and derived layer expressions like gdsfactory 10's helper,
    and also handles levels declared with plain layer tuples.
    """
    result = gf.Component()
    for level in layer_stack.layers.values():
        layer = level.layer
        derived_layer = getattr(level, "derived_layer", None)
        if derived_layer is not None:
            output_layer = resolve_layer_tuple(derived_layer)
        elif isinstance(layer, LogicalLayer):
            output_layer = resolve_layer_tuple(layer)
        elif isinstance(layer, tuple | list):
            output_layer = resolve_layer_tuple(layer)
        else:
            first = getattr(layer, "layer1", None)
            if first is None:
                continue
            output_layer = resolve_layer_tuple(first)
        if isinstance(layer, LogicalLayer | gf.technology.DerivedLayer):
            for outer, holes in _expression_polygons(
                component, layer, include_holes=True
            ):
                result.add_polygon(outer, layer=output_layer, holes=holes)
        else:
            for polygon in layer_polygons(component, layer):
                result.add_polygon(polygon, layer=output_layer)
    for port in component.ports:
        result.add_port(name=port.name, port=port)
    return result


def _expression_polygons(
    component: gf.Component,
    expression: LogicalLayer | gf.technology.DerivedLayer,
    include_holes: bool = False,
) -> list[Any]:
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    def geometry(layer: object):
        if isinstance(layer, gf.technology.DerivedLayer):
            first = geometry(layer.layer1)
            second = geometry(layer.layer2)
            operation = layer.operation
            if operation in ("and", "&"):
                return first & second
            if operation in ("or", "|"):
                return first | second
            if operation in ("xor", "^"):
                return first ^ second
            if operation in ("not", "-"):
                return first.difference(second)
            raise ValueError(f"Unknown derived layer operation {operation!r}")
        layer_tuple = resolve_layer_tuple(layer)
        walks = component.get_polygons(
            merge=True, by="tuple", layers=[layer_tuple]
        ).get(layer_tuple, [])
        polygons = [
            Polygon(walk).buffer(0) for walk in walks if len(walk) >= 3
        ]
        return unary_union(polygons) if polygons else Polygon()

    result = geometry(expression)
    if result.is_empty:
        return []
    parts = list(getattr(result, "geoms", [result]))
    polygons = [
        part for part in parts if part.geom_type == "Polygon" and not part.is_empty
    ]
    if include_holes:
        return [
            (
                list(part.exterior.coords),
                [list(hole.coords) for hole in part.interiors],
            )
            for part in polygons
        ]
    return [list(part.exterior.coords) for part in polygons]


def layer_polygons(component: gf.Component, layer: object) -> list[Any]:
    """Return a component's merged polygons for a layer expression.

    Layer expressions include tuples, logical and derived layers, layer levels
    and serialized stack entries.
    """
    expression = layer.layer if isinstance(layer, LayerLevel) else layer
    if isinstance(expression, Mapping):
        return layer_polygons(component, resolve_layer_tuple(expression))
    if isinstance(expression, LogicalLayer | gf.technology.DerivedLayer):
        return _expression_polygons(component, expression)
    layer_tuple = resolve_layer_tuple(expression)
    return list(
        component.get_polygons(merge=True, by="tuple", layers=[layer_tuple]).get(
            layer_tuple, []
        )
    )
