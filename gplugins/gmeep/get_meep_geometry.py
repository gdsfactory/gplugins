from __future__ import annotations

import gdsfactory as gf
import meep as mp
import numpy as np

from gdsfactory.pdk import get_layer_stack
from gdsfactory.technology import LayerStack
from gdsfactory.typings import ComponentSpec, CrossSectionSpec, LayerSpecs

from gplugins.common.utils.layer_stack import (
    component_with_derived_layers,
    resolve_layer_tuple,
)
from gplugins.gmeep.get_material import get_material


def get_meep_geometry_from_component(
    component: ComponentSpec,
    layer_stack: LayerStack | None = None,
    material_name_to_meep: dict[str, str | float] | None = None,
    wavelength: float = 1.55,
    dispersive: bool = False,
    exclude_layers: LayerSpecs | None = None,
    **kwargs,
) -> list[mp.GeometricObject]:
    """Returns Meep geometry from a gdsfactory component.

    Args:
        component: gdsfactory component.
        layer_stack: for material layers.
        material_name_to_meep: maps layer_stack name to meep material name.
        wavelength: in um.
        dispersive: add dispersion.
        exclude_layers: these layers are ignored during geometry creation.
        kwargs: settings.
    """
    component = gf.get_component(component=component, **kwargs)
    layer_stack = layer_stack or get_layer_stack()
    component_with_booleans = component_with_derived_layers(component, layer_stack)
    polygons_per_layer = component_with_booleans.get_polygons_points(
        merge=True, by="tuple"
    )

    geometry = []
    exclude_layer_tuples = (
        {tuple(gf.get_layer(layer_spec)) for layer_spec in exclude_layers}
        if exclude_layers is not None
        else set()
    )

    # TODO: currently ignores width_to_z, z_to_bias, bias, mesh_order of level
    for level in layer_stack.layers.values():
        try:
            layer_tuple = resolve_layer_tuple(level)
        except (KeyError, TypeError, ValueError):
            continue
        if layer_tuple in exclude_layer_tuples or layer_tuple not in polygons_per_layer:
            continue

        sw_angle = np.pi * level.sidewall_angle / 180
        for polygon in polygons_per_layer[layer_tuple]:
            vertices = [mp.Vector3(p[0], p[1], level.zmin) for p in polygon]
            material_name = level.material

            if material_name:
                material = get_material(
                    name=material_name,
                    dispersive=dispersive,
                    material_name_to_meep=material_name_to_meep,
                    wavelength=wavelength,
                )
                geometry.append(
                    mp.Prism(
                        vertices=vertices,
                        height=level.thickness,
                        sidewall_angle=sw_angle,    # TODO: libctl has issues with slanted prisms -> incorrect geometry
                        material=material,
                    )
                )
    return geometry


def get_meep_geometry_from_cross_section(
    cross_section: CrossSectionSpec,
    extension_length: float | None = None,
    layer_stack: LayerStack | None = None,
    material_name_to_meep: dict[str, str | float] | None = None,
    wavelength: float = 1.55,
    dispersive: bool = False,
    **kwargs,
) -> list[mp.GeometricObject]:
    x = gf.get_cross_section(cross_section=cross_section, **kwargs)
    x_sections = x.get_sections()

    layer_stack = layer_stack or get_layer_stack()

    layer_to_thickness = {}
    layer_to_material = {}
    layer_to_zmin = {}
    layer_to_sidewall_angle = {}
    for level in layer_stack.layers.values():
        try:
            layer_tuple = resolve_layer_tuple(level)
        except (KeyError, TypeError, ValueError):
            continue
        layer_to_thickness[layer_tuple] = level.thickness
        layer_to_material[layer_tuple] = level.material
        layer_to_zmin[layer_tuple] = level.zmin
        layer_to_sidewall_angle[layer_tuple] = level.sidewall_angle

    geometry = []
    for section in x_sections:
        print(f"section: {section}")
        layer = tuple(gf.get_layer(section.layer))

        if layer in layer_to_thickness and layer in layer_to_material:
            height = layer_to_thickness[layer]
            width = section.width
            offset = section.offset

            zmin_um = layer_to_zmin[layer] + (0 if height > 0 else -height)
            # center = mp.Vector3(0, 0, (zmin_um + height) / 2)

            material_name = layer_to_material[layer]
            material = get_material(
                name=material_name,
                dispersive=dispersive,
                material_name_to_meep=material_name_to_meep,
                wavelength=wavelength,
            )
            index = material.epsilon(1 / wavelength)[0, 0] ** 0.5
            print(f"add {material_name!r} layer with index {index}")
            # Don't need to use prism unless using sidewall angles
            if layer in layer_to_sidewall_angle:
                # If using a prism, all dimensions need to be finite
                xspan = extension_length or 1
                p = mp.Prism(
                    vertices=[
                        mp.Vector3(x=-xspan / 2, y=-width / 2, z=zmin_um),
                        mp.Vector3(x=-xspan / 2, y=width / 2, z=zmin_um),
                        mp.Vector3(x=xspan / 2, y=width / 2, z=zmin_um),
                        mp.Vector3(x=xspan / 2, y=-width / 2, z=zmin_um),
                    ],
                    height=height,
                    center=mp.Vector3(y=offset, z=height / 2 + zmin_um),
                    sidewall_angle=np.deg2rad(layer_to_sidewall_angle[layer]),
                    material=material,
                )
                geometry.append(p)

            else:
                xspan = extension_length or mp.inf
                geometry.append(
                    mp.Block(
                        size=mp.Vector3(xspan, width, height),
                        material=material,
                        center=mp.Vector3(y=offset, z=height / 2 + zmin_um),
                    )
                )
    return geometry


if __name__ == "__main__":
    import matplotlib.pyplot as plt

    import gplugins.gmeep as gm

    c = gf.components.straight()
    sp = gm.write_sparameters_meep(
        c, run=False, ymargin_top=3, ymargin_bot=3, is_3d=True
    )
    plt.show()
    # c.show()
