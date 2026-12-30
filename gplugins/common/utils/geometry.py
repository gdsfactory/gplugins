"""Shapely helpers for gdsfactory 10 component geometry."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import gdsfactory as gf
import shapely
from gdsfactory.technology import DerivedLayer, LogicalLayer
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union

from gplugins.common.utils.layer_stack import layer_polygons, resolve_layer_tuple


def round_coordinates(geom: Any, ndigits: int = 4) -> Any:
    """Round coordinates to ndigits to eliminate floating point errors."""

    def _round_coords(x: float, y: float, z: float | None = None) -> list[float]:
        x = round(x, ndigits)
        y = round(y, ndigits)

        if z is not None:
            z = round(x, ndigits)

        return [c for c in (x, y, z) if c is not None]

    return shapely.ops.transform(_round_coords, geom)


def _polygonal(geom: Any) -> Any:
    """Keep only the polygonal parts of a geometry."""
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    if geom.geom_type == "GeometryCollection":
        polygons = [
            part
            for part in geom.geoms
            if part.geom_type in ("Polygon", "MultiPolygon")
        ]
        return unary_union(polygons) if polygons else Polygon()
    return Polygon()


def polygons_to_shapely(
    polygons: Sequence[Any],
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
) -> Any:
    """Convert gdsfactory polygon walks into one merged shapely geometry."""
    shapely_polygons = []
    for walk in polygons:
        if isinstance(walk, Polygon):
            polygon = walk
        elif len(walk) >= 3:
            polygon = _polygonal(Polygon(walk).buffer(0))
        else:
            continue
        if polygon.is_empty:
            continue
        shapely_polygons.append(round_coordinates(polygon, round_tol))

    if not shapely_polygons:
        return Polygon()
    merged = unary_union(shapely_polygons)
    if simplify_tol and simplify_tol > 0:
        return merged.simplify(simplify_tol, preserve_topology=False)
    return merged


def layer_to_shapely_polygons(
    component: gf.Component,
    layer: object,
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
) -> Any:
    """Convert one component layer expression to a merged shapely geometry."""
    return polygons_to_shapely(
        layer_polygons(component, layer),
        round_tol=round_tol,
        simplify_tol=simplify_tol,
    )


def fuse_polygons(
    component: gf.Component,
    layer: object,
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
    offset_tol: float | None = None,
) -> Any:
    """Take all polygons from a layer and return a merged shapely geometry."""
    return layer_to_shapely_polygons(
        component,
        layer,
        round_tol=round_tol,
        simplify_tol=simplify_tol,
    )


def region_to_shapely_polygons(region: Any) -> MultiPolygon:
    """Convert a gdsfactory component or polygon lists to shapely polygons."""
    if isinstance(region, gf.Component):
        polygons = [
            polygon
            for layer_polys in region.get_polygons(merge=True, by="tuple").values()
            for polygon in layer_polys
        ]
        geometry = polygons_to_shapely(polygons)
        if geometry.geom_type == "MultiPolygon":
            return geometry
        if geometry.geom_type == "Polygon":
            return MultiPolygon([geometry])
        return MultiPolygon()
    if hasattr(region, "each"):  # klayout Region
        polygons = []
        for polygon in region.each():
            exterior = [
                (point.x / 1000, point.y / 1000)
                for point in polygon.each_point_hull()
            ]
            holes = [
                [
                    (point.x / 1000, point.y / 1000)
                    for point in polygon.each_point_hole(index)
                ]
                for index in range(polygon.holes())
            ]
            polygons.append(Polygon(exterior, holes))
        return MultiPolygon(polygons)
    geometry = polygons_to_shapely(list(region))
    if geometry.geom_type == "MultiPolygon":
        return geometry
    if geometry.geom_type == "Polygon":
        return MultiPolygon([geometry])
    return MultiPolygon()


def cleanup_component(
    component: gf.Component,
    layer_stack: Any,
    round_tol: int = 2,
    simplify_tol: float = 1e-2,
) -> dict[str, Any]:
    """Process component polygons before meshing."""
    return {
        layername: layer_to_shapely_polygons(
            component,
            level,
            round_tol=round_tol,
            simplify_tol=simplify_tol,
        )
        for layername, level in layer_stack.layers.items()
        if level.layer is not None
    }


def cleanup_component_layermap(
    component: gf.Component,
    layermap: Any,
    round_tol: int = 2,
    simplify_tol: float = 1e-2,
) -> dict[str, Any]:
    """Process component polygons before processing.

    Uses layermap (design layers) names.

    Args:
        component: gdsfactory component
        layermap: LayerMap object or dict with layer names as keys
        round_tol: tolerance for rounding coordinates
        simplify_tol: tolerance for polygon simplification
    """
    if hasattr(layermap, "items"):
        layer_dict = dict(layermap.items())
    else:
        layer_dict = vars(layermap)

    return {
        layername: layer_to_shapely_polygons(
            component,
            resolve_layer_tuple(layer),
            round_tol=round_tol,
            simplify_tol=simplify_tol,
        )
        for layername, layer in layer_dict.items()
        if not layername.startswith("_")
    }
