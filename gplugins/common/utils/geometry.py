"""Geometry helpers built on gdsfactory's Rust region kernel."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import gdsfactory as gf
from gdsfactory._gdsf import kernel

from gplugins.common.utils.layer_stack import resolve_layer_tuple
from gplugins.common.utils.regions import (
    component_layer_region,
    region_to_polygons,
    walks_to_region,
)


def region_to_shapely(
    region: kernel.Region, dbu: float = 1e-3, simplify_tol: float = 0.0
) -> Any:
    """Convert a kernel Region to a shapely geometry at the shapely boundary."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    polygons = [
        Polygon(outer, holes)
        for outer, holes in region_to_polygons(region, dbu)
        if len(outer) >= 3
    ]
    geometry = unary_union(polygons) if polygons else Polygon()
    if simplify_tol > 0 and not geometry.is_empty:
        return geometry.simplify(simplify_tol, preserve_topology=False)
    return geometry


def polygons_to_shapely(
    polygons: Sequence[Any],
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
) -> Any:
    """Convert gdsfactory polygon walks into one merged shapely geometry."""
    return region_to_shapely(
        walks_to_region(polygons), simplify_tol=simplify_tol
    )


def layer_to_region(
    component: gf.Component,
    layer: object,
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
) -> kernel.Region:
    """Convert one component layer expression to a merged kernel Region."""
    return component_layer_region(component, layer)


def layer_to_shapely_polygons(
    component: gf.Component,
    layer: object,
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
) -> Any:
    """Convert one component layer expression to a merged shapely geometry."""
    return region_to_shapely(
        component_layer_region(component, layer),
        dbu=component.kcl.dbu,
        simplify_tol=simplify_tol,
    )


def fuse_polygons(
    component: gf.Component,
    layer: object,
    round_tol: int = 4,
    simplify_tol: float = 1e-4,
    offset_tol: float | None = None,
) -> kernel.Region:
    """Take all polygons from a layer and return a merged kernel Region."""
    return component_layer_region(component, layer)


def region_to_shapely_polygons(region: Any) -> Any:
    """Convert a gdsfactory component or kernel Region to shapely polygons."""
    from shapely.geometry import MultiPolygon, Polygon

    if isinstance(region, gf.Component):
        polygons = []
        for layer_polygons in region.get_polygons(merge=True, by="tuple").values():
            polygons.extend(
                Polygon(walk).buffer(0) for walk in layer_polygons if len(walk) >= 3
            )
        from shapely.ops import unary_union

        geometry = unary_union(polygons) if polygons else Polygon()
    elif isinstance(region, kernel.Region):
        polygons = [
            Polygon(outer, holes)
            for outer, holes in region_to_polygons(region)
            if len(outer) >= 3
        ]
        from shapely.ops import unary_union

        geometry = unary_union(polygons) if polygons else Polygon()
    else:
        geometry = region_to_shapely(walks_to_region(list(region)))
    parts = list(getattr(geometry, "geoms", [geometry]))
    return MultiPolygon([part for part in parts if part.geom_type == "Polygon"])


def cleanup_component(
    component: gf.Component,
    layer_stack: Any,
    round_tol: int = 2,
    simplify_tol: float = 1e-2,
) -> dict[str, kernel.Region]:
    """Process component polygons before meshing.

    ``round_tol`` and ``simplify_tol`` are accepted for compatibility. Kernel
    regions snap to the component database grid and are not simplified.
    """
    return {
        layername: component_layer_region(component, level)
        for layername, level in layer_stack.layers.items()
        if level.layer is not None
    }


def cleanup_component_layermap(
    component: gf.Component,
    layermap: Any,
    round_tol: int = 2,
    simplify_tol: float = 1e-2,
) -> dict[str, kernel.Region]:
    """Process component polygons before processing.

    Uses layermap (design layers) names. ``round_tol`` and ``simplify_tol`` are
    accepted for compatibility and ignored by the kernel region path.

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
        layername: component_layer_region(component, resolve_layer_tuple(layer))
        for layername, layer in layer_dict.items()
        if not layername.startswith("_")
    }
