"""Geometry helpers built on gdsfactory's Rust region kernel."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

import gdsfactory as gf
from gdsfactory._gdsf import kernel
from gdsfactory.technology import DerivedLayer, LayerLevel, LogicalLayer

from gplugins.common.utils.layer_stack import layer_polygons, resolve_layer_tuple

type Coordinate = tuple[float, float]


def _strip_closing(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    while len(points) > 1 and points[0] == points[-1]:
        points = points[:-1]
    return points


def points_to_dbu(
    points: Iterable[Sequence[float]], dbu: float = 1e-3
) -> list[tuple[int, int]]:
    """Convert micron points to integer database units."""
    return _strip_closing([(round(point[0] / dbu), round(point[1] / dbu)) for point in points])


def points_to_um(
    points: Iterable[Sequence[int]], dbu: float = 1e-3
) -> list[Coordinate]:
    """Convert integer database-unit points to microns."""
    return [(point[0] * dbu, point[1] * dbu) for point in points]


def polygon_contours_to_region(
    contours: Sequence[Any], dbu: float = 1e-3
) -> kernel.Region:
    """Convert gdsfactory polygon contours to a merged kernel Region."""
    polygons = []
    for contour in contours:
        outer = points_to_dbu(contour.exterior, dbu)
        holes = [points_to_dbu(hole, dbu) for hole in contour.holes]
        if len(outer) >= 3:
            polygons.append(kernel.Polygon(outer, holes))
    return kernel.Region(polygons).merged()


def walks_to_region(
    walks: Iterable[Sequence[Sequence[float]]], dbu: float = 1e-3
) -> kernel.Region:
    """Convert polygon boundary walks to a merged kernel Region."""
    region = kernel.Region()
    for walk in walks:
        points = points_to_dbu(walk, dbu)
        if len(points) >= 3:
            # Each walk gets its own even-odd fill so holes encoded by touching
            # contours work, then walks are unioned like the old shapely path.
            walk_region = kernel.Region.from_walks(
                [kernel.Contour(points)], kernel.FillRule.EvenOdd
            )
            region = region | walk_region
    return region.merged() if not region.is_empty() else region


def _layer_region(
    component: gf.Component, layer: object, dbu: float
) -> kernel.Region:
    if layer is None:
        return kernel.Region()
    if isinstance(layer, LayerLevel):
        return _layer_region(component, layer.layer, dbu)
    if isinstance(layer, LogicalLayer):
        region = _layer_region(component, layer.layer, dbu)
        for dx, dy, mode in zip(
            layer.sizings_xoffsets,
            layer.sizings_yoffsets,
            layer.sizings_modes,
            strict=False,
        ):
            if dx or dy:
                region = region.sized(round(dx), round(dy), mode)
        return region
    if isinstance(layer, DerivedLayer):
        first = _layer_region(component, layer.layer1, dbu)
        second = _layer_region(component, layer.layer2, dbu)
        operation = layer.operation
        if operation in ("and", "&"):
            return first & second
        if operation in ("or", "|"):
            return first | second
        if operation in ("xor", "^"):
            return first ^ second
        if operation in ("not", "-"):
            return first - second
        raise ValueError(f"Unknown derived layer operation {operation!r}")
    try:
        layer_tuple = resolve_layer_tuple(layer)
    except (KeyError, TypeError, ValueError):
        return walks_to_region(layer_polygons(component, layer), dbu)
    extracted = component.extract(layers=[layer_tuple])
    return polygon_contours_to_region(
        extracted.polygon_contours(layer_tuple, exact=True), dbu
    )


def component_layer_region(
    component: gf.Component, layer: object, dbu: float | None = None
) -> kernel.Region:
    """Return the merged kernel Region of one layer of a component."""
    dbu = component.kcl.dbu if dbu is None else dbu
    return _layer_region(component, layer, dbu)


def component_regions(
    component: gf.Component,
    layers: Iterable[object] | None = None,
    dbu: float | None = None,
) -> dict[tuple[int, int], kernel.Region]:
    """Return merged kernel Regions for the requested layers of a component."""
    dbu = component.kcl.dbu if dbu is None else dbu
    layer_tuples = (
        [gf.get_layer_tuple(layer) for layer in layers]
        if layers is not None
        else [tuple(layer) for layer in component.layers]
    )
    return {
        layer: component_layer_region(component, layer, dbu=dbu)
        for layer in layer_tuples
    }


def _open_ring(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    return _strip_closing(points)


def region_to_polygons(
    region: kernel.Region, dbu: float = 1e-3
) -> list[tuple[list[Coordinate], list[list[Coordinate]]]]:
    """Return exterior and hole coordinates in microns for each region polygon."""
    polygons = []
    for polygon in region.each():
        outer = points_to_um(_open_ring(polygon.outer.points()), dbu)
        holes = [
            points_to_um(_open_ring(hole.points()), dbu) for hole in polygon.holes
        ]
        polygons.append((outer, holes))
    return polygons


def component_from_regions(
    regions: dict[tuple[int, int], kernel.Region],
    name: str | None = None,
    dbu: float = 1e-3,
) -> gf.Component:
    """Create a component holding the polygons of each kernel Region."""
    component = gf.Component(name=name) if name else gf.Component()
    for layer, region in regions.items():
        for outer, holes in region_to_polygons(region, dbu):
            if len(outer) >= 3:
                component.add_polygon(outer, layer=layer, holes=holes)
    return component


def region_bounds_um(
    region: kernel.Region, dbu: float = 1e-3
) -> tuple[tuple[float, float], tuple[float, float]]:
    """Return the region bounding box in microns."""
    bbox = region.bbox()
    return (
        (bbox.left * dbu, bbox.bottom * dbu),
        (bbox.right * dbu, bbox.top * dbu),
    )


def region_contains_point(
    region: kernel.Region, point: Coordinate, dbu: float = 1e-3
) -> bool:
    """Return whether a micron point lies inside or on the region."""
    location = region.point_in_region((round(point[0] / dbu), round(point[1] / dbu)))
    return location != kernel.PointLocation.Outside


def _convex_hull(points: Sequence[tuple[int, int]]) -> list[tuple[int, int]]:
    """Return the convex hull of integer points in counter-clockwise order."""
    unique = sorted(set(points))
    if len(unique) <= 1:
        return unique

    def cross(
        origin: tuple[int, int], first: tuple[int, int], second: tuple[int, int]
    ) -> int:
        return (first[0] - origin[0]) * (second[1] - origin[1]) - (
            first[1] - origin[1]
        ) * (second[0] - origin[0])

    lower: list[tuple[int, int]] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    upper: list[tuple[int, int]] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def edge_pairs_polygons(edge_pairs: kernel.EdgePairs) -> kernel.Region:
    """Build marker polygons from DRC edge pairs as KLayout's polygons() does."""
    polygons = []
    for pair in edge_pairs.each():
        points = [pair.first.p1, pair.first.p2, pair.second.p1, pair.second.p2]
        hull = _convex_hull(points)
        if len(hull) >= 3 and abs(kernel.Polygon(hull).signed_area2()) > 0:
            polygons.append(kernel.Polygon(hull))
    return kernel.Region(polygons)


def edge_pairs_area(edge_pairs: kernel.EdgePairs) -> int:
    """Return the area of the marker polygons of a DRC edge-pair collection."""
    return edge_pairs_polygons(edge_pairs).area()


def distance_to_boundary(
    region: kernel.Region, point: Coordinate, dbu: float = 1e-3
) -> float:
    """Return the distance in microns from a point to the region boundary."""
    px, py = point
    min_distance = float("inf")
    for edge in region.edges().each():
        x1, y1 = edge.p1[0] * dbu, edge.p1[1] * dbu
        x2, y2 = edge.p2[0] * dbu, edge.p2[1] * dbu
        dx, dy = x2 - x1, y2 - y1
        length_squared = dx * dx + dy * dy
        if length_squared == 0:
            distance = ((px - x1) ** 2 + (py - y1) ** 2) ** 0.5
        else:
            t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length_squared))
            distance = ((px - (x1 + t * dx)) ** 2 + (py - (y1 + t * dy)) ** 2) ** 0.5
        min_distance = min(min_distance, distance)
    return min_distance


def point_in_polygon(point: Coordinate, outer: Sequence[float], holes: Sequence) -> bool:
    """Return whether a point is inside a polygon with holes using even-odd fill."""
    x, y = point
    crossings = 0

    def count_crossings(ring: Sequence[Sequence[float]]) -> int:
        count = 0
        n = len(ring)
        for index in range(n):
            x1, y1 = ring[index][0], ring[index][1]
            x2, y2 = ring[(index + 1) % n][0], ring[(index + 1) % n][1]
            if (y1 > y) != (y2 > y):
                x_intersect = (x2 - x1) * (y - y1) / (y2 - y1) + x1
                if x < x_intersect:
                    count += 1
        return count

    crossings += count_crossings(outer)
    for hole in holes:
        crossings += count_crossings(hole)
    return crossings % 2 == 1


def representative_point(
    outer: Sequence[float], holes: Sequence[Sequence[Sequence[float]]] = ()
) -> Coordinate:
    """Return a point guaranteed to lie inside a polygon with holes."""
    ys = [point[1] for point in outer]
    ymin, ymax = min(ys), max(ys)
    for fraction in (0.5, 0.37, 0.63, 0.23, 0.77, 0.11, 0.89):
        y = ymin + (ymax - ymin) * fraction
        xs: list[float] = []
        for ring in (outer, *holes):
            n = len(ring)
            for index in range(n):
                x1, y1 = ring[index][0], ring[index][1]
                x2, y2 = ring[(index + 1) % n][0], ring[(index + 1) % n][1]
                if (y1 > y) != (y2 > y):
                    xs.append(x1 + (x2 - x1) * (y - y1) / (y2 - y1))
        xs.sort()
        for index in range(0, len(xs) - 1, 2):
            if xs[index + 1] - xs[index] > 1e-9:
                return ((xs[index] + xs[index + 1]) / 2, y)
    return ((min(p[0] for p in outer) + max(p[0] for p in outer)) / 2, ymin)



def region_representative_point(
    region: kernel.Region, dbu: float = 1e-3
) -> Coordinate:
    """Return a point inside the first polygon of a non-empty region."""
    polygons = region_to_polygons(region, dbu)
    if not polygons:
        raise ValueError("Cannot find a representative point in an empty region")
    outer, holes = polygons[0]
    return representative_point(outer, holes)
