import operator
from functools import reduce

from gdsfactory._gdsf import kernel
from gdsfactory.typings import Layer, LayerSpecs

from gplugins.common.utils.regions import points_to_dbu, region_to_polygons
from gplugins.meshwell import get_u_bounds_polygons


def _to_region(polygons, dbu: float = 1e-3) -> kernel.Region:
    """Convert a shapely geometry or kernel Region to a kernel Region."""
    if isinstance(polygons, kernel.Region):
        return polygons
    if hasattr(polygons, "geoms"):
        polygons = polygons.geoms
    region = kernel.Region()
    for polygon in polygons if hasattr(polygons, "__iter__") else [polygons]:
        if hasattr(polygon, "exterior"):
            outer = points_to_dbu(list(polygon.exterior.coords), dbu)
            holes = [
                points_to_dbu(list(hole.coords), dbu) for hole in polygon.interiors
            ]
            region = region | kernel.Region([kernel.Polygon(outer, holes)])
        else:
            region = region | kernel.Region([polygon])
    return region


def get_mask_polygons(
    layer_polygons_dict,
    layer,
    layers_or,
    layers_and,
    layers_diff,
    layers_xor,
    buffer_tol=1e-3,
    dbu: float = 1e-3,
):
    """(3D simulations) Returns mask polygons for the combination of layers."""
    layer_polygons = _to_region(layer_polygons_dict[layer], dbu)

    for or_layer in layers_or:
        layer_polygons = layer_polygons | _to_region(layer_polygons_dict[or_layer], dbu)
    for and_layer in layers_and:
        layer_polygons = layer_polygons & _to_region(layer_polygons_dict[and_layer], dbu)
    for diff_layer in layers_diff:
        layer_polygons = layer_polygons - _to_region(layer_polygons_dict[diff_layer], dbu)
    for xor_layer in layers_xor:
        layer_polygons = layer_polygons ^ _to_region(layer_polygons_dict[xor_layer], dbu)

    rounded = round(buffer_tol / dbu)
    return layer_polygons.sized(-rounded, 2).sized(rounded, 2)


def add_mask_polygons(layer_polygons, name, dbu: float = 1e-3):
    """Returns polygons strings for 3D masks."""
    return_str_lines = []
    polygon_names = ""
    polygons = (
        region_to_polygons(layer_polygons, dbu)
        if isinstance(layer_polygons, kernel.Region)
        else [
            (list(polygon.exterior.coords)[:-1], [])
            for polygon in (
                layer_polygons.geoms
                if hasattr(layer_polygons, "geoms")
                else [layer_polygons]
            )
            if not polygon.is_empty
        ]
    )
    for i, (outer, _holes) in enumerate(polygons):
        if not outer:
            continue
        coordinates_x = [x for x, y in outer]
        coordinates_y = [y for x, y in outer]
        coordinates = reduce(operator.add, zip(coordinates_x, coordinates_y))
        segments = ""
        for coordinate in coordinates:
            segments += f"{coordinate:1.3f} "
        polygon_name = f"{name}_{i}"
        polygon_names += f"{polygon_name}" if i == 0 else f" {polygon_name}"
        line = f"polygon name={polygon_name} segments= {{ {segments}}}\n"
        return_str_lines.append(line)
    return return_str_lines, polygon_names


def get_mask_segments_xsection(
    layer_polygons_dict,
    xsection_bounds,
    layer,
    layers_or,
    layers_and,
    layers_diff,
    layers_xor,
    u_offset: float = 0.0,
    dbu: float = 1e-3,
):
    """(2D simulations) Returns mask polygons for the combination of layers, and cross-sectional line."""
    polygons = get_mask_polygons(
        layer_polygons_dict=layer_polygons_dict,
        layer=layer,
        layers_or=layers_or,
        layers_and=layers_and,
        layers_diff=layers_diff,
        layers_xor=layers_xor,
        dbu=dbu,
    )

    bounds_list = get_u_bounds_polygons(
        polygons=polygons,
        xsection_bounds=xsection_bounds,
        u_offset=u_offset,
    )

    segments_str = ""
    for x in [item for sublist in bounds_list for item in sublist]:
        segments_str += f"{x:1.3f} "

    return segments_str


def get_sentaurus_mask_3D(
    layer_polygons_dict,
    name: str,
    layer: Layer = None,
    layers_or: LayerSpecs = None,
    layers_and: LayerSpecs = None,
    layers_diff: LayerSpecs = None,
    layers_xor: LayerSpecs = None,
    positive_tone: bool = True,
    dbu: float = 1e-3,
) -> list[str]:
    """Returns the 3D Sentaurus mask script line for the given layer + extra layers.

    Arguments:
        layer_polygons_dict: dict of layernames --> shapely (multi)polygons
        name: name of the mask
        layer: main layer for this mask
        layers_or: other layers' polygons to union with layer polygons
        layers_diff: other layers' polygons to diff with layer polygons
        layers_and: other layers' polygons to intersect with layer polygons
        layers_xor: other layers' polygons to exclusive or with layer polygons
        positive_tone: whether to invert the resulting mask (False) or not (True)
    """
    return_str_lines = []

    layers_or = layers_or or []
    layers_and = layers_and or []
    layers_diff = layers_diff or []
    layers_xor = layers_xor or []

    if layer is None:
        return []
    else:
        layer_polygons = get_mask_polygons(
            layer_polygons_dict=layer_polygons_dict,
            layer=layer,
            layers_or=layers_or,
            layers_and=layers_and,
            layers_diff=layers_diff,
            layers_xor=layers_xor,
            dbu=dbu,
        )

    # Add polygons
    polygon_strings, polygon_names = add_mask_polygons(layer_polygons, name, dbu=dbu)
    return_str_lines += polygon_strings

    # Add mask step
    tone = "" if positive_tone else "negative"
    line = f"mask name={name} polygons= {{ {polygon_names}}} {tone}\n"
    return_str_lines.append(line)

    exists = bool(layer_polygons)

    return return_str_lines, exists


def get_sentaurus_mask_2D(
    layer_polygons_dict,
    name: str,
    xsection_bounds: tuple[tuple[float, float], tuple[float, float]] | None = None,
    u_offset: float = 0.0,
    layer: Layer = None,
    layers_or: LayerSpecs = None,
    layers_and: LayerSpecs = None,
    layers_diff: LayerSpecs = None,
    layers_xor: LayerSpecs = None,
    positive_tone: bool = True,
    dbu: float = 1e-3,
) -> list[str]:
    """Returns the 2D Sentaurus mask script line for the given layer + extra layers.

    Arguments:
        layer_polygons_dict: dict of layernames --> shapely (multi)polygons.
        name: name of the mask.
        xsection_bounds: cross-sectional line bounds (only for 2D simulations).
        u_offset: offset for the cross-sectional line.
        layer: main layer for this mask.
        layers_or: other layers' polygons to union with layer polygons.
        layers_and: other layers' polygons to intersect with layer polygons.
        layers_diff: other layers' polygons to diff with layer polygons.
        layers_xor: other layers' polygons to exclusive or with layer polygons.
        positive_tone: whether to invert the resulting mask (False) or not (True).
    """
    layers_or = layers_or or []
    layers_and = layers_and or []
    layers_diff = layers_diff or []
    layers_xor = layers_xor or []

    if layer is None:
        return []
    else:
        layer_bounds = get_mask_segments_xsection(
            layer_polygons_dict=layer_polygons_dict,
            xsection_bounds=xsection_bounds,
            layer=layer,
            layers_or=layers_or,
            layers_and=layers_and,
            layers_diff=layers_diff,
            layers_xor=layers_xor,
            u_offset=u_offset,
            dbu=dbu,
        )

    # Add mask step
    tone = "" if positive_tone else "negative"

    if layer_bounds:
        exists = True
    else:
        exists = False

    return f"mask name={name} segments= {{ {layer_bounds}}} {tone}\n", exists


if __name__ == "__main__":
    test_polygon = kernel.Region(
        [kernel.Polygon([(0, 0), (0, 1000), (1000, 1000), (1000, 0)])]
    )

    test_layer_polygons_dict = {}
    test_layer_polygons_dict[(10, 0)] = test_polygon

    print(
        get_sentaurus_mask_3D(
            test_layer_polygons_dict, layer=(10, 0), name="test_layer"
        )
    )

    print(
        get_sentaurus_mask_2D(
            test_layer_polygons_dict,
            xsection_bounds=((0, 0), (0.5, 0.5)),
            layer=(10, 0),
            name="test_layer",
        )
    )
