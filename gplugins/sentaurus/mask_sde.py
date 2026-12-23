import operator
from functools import reduce

from gdsfactory._gdsf import kernel
from gdsfactory.typings import Layer, LayerSpecs

from gplugins.common.utils.regions import points_to_dbu, region_to_polygons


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


def add_mask_polygons(layer_polygons, dbu: float = 1e-3):
    """Returns polygons strings for 3D masks."""
    return_str_lines = []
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
    for outer, _holes in polygons:
        if not outer:
            continue
        coordinates_x = [x for x, y in outer]
        coordinates_y = [y for x, y in outer]
        coordinates = reduce(operator.add, zip(coordinates_x, coordinates_y))
        segments = ""
        for coordinate in coordinates:
            segments += f"{coordinate:1.3f} "
        line = f"(list {segments})"
        return_str_lines.append(line)
    return return_str_lines


def get_sentaurus_mask_3D(
    layer_polygons_dict,
    name: str,
    layer: Layer = None,
    layers_or: LayerSpecs = None,
    layers_and: LayerSpecs = None,
    layers_diff: LayerSpecs = None,
    layers_xor: LayerSpecs = None,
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
    """
    return_str = ""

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

    # Add mask step
    return_str += f'(sdepe:generate-mask "{name}" (list\n'
    polygon_strings = add_mask_polygons(layer_polygons, dbu=dbu)
    for i, polygon_string in enumerate(polygon_strings):
        return_str += polygon_string
        if i < len(polygon_strings):
            return_str += "\n"
    return_str += "))\n"

    exists = bool(layer_polygons)

    return return_str, exists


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
