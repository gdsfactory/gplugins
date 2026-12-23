from functools import cached_property
from hashlib import md5
from typing import TypeAlias

import gdsfactory as gf
import numpy as np
from gdsfactory.component import Component
from gdsfactory.pdk import get_layer_name, get_layer_stack
from gdsfactory.technology import DerivedLayer, LayerLevel, LayerStack, LogicalLayer
from numpy.typing import NDArray
from pydantic import (
    BaseModel,
    ConfigDict,
    NonNegativeFloat,
    computed_field,
)

from ..types import AnyRegion, GFComponent
from ..utils.geometry import (
    cleanup_component,
    cleanup_component_layermap,
    fuse_polygons,
)
from ..utils.layer_stack import resolve_layer_tuple
from ..utils.regions import region_bounds_um

Coordinate: TypeAlias = tuple[float, float]


def move_polar_rad_copy(
    pos: Coordinate, angle: float, length: float
) -> NDArray[np.float64]:
    """Returns the points of a position (pos) with angle, shifted by length.

    Args:
        pos: position.
        angle: in radians.
        length: extension length in um.
    """
    c = np.cos(angle)
    s = np.sin(angle)
    return pos + length * np.array([c, s])


class LayeredComponentBase(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        arbitrary_types_allowed=True,
        allow_inf_nan=False,
        validate_return=True,
    )

    component: GFComponent
    layer_stack: LayerStack
    extend_ports: NonNegativeFloat = 0.0
    port_offset: float = 0.0
    pad_xy_inner: float = 0.0
    pad_xy_outer: NonNegativeFloat = 0.0
    pad_z_inner: float = 0.0
    pad_z_outer: NonNegativeFloat = 0.0
    wafer_layer: tuple[int, int] = (999, 0)
    slice_stack: tuple[int, int | None] = (0, None)

    def __hash__(self):
        """Returns a hash of the model dump."""
        if not hasattr(self, "_hash"):
            dump = str.encode(self.model_dump_json())
            self._hash = int(md5(dump).hexdigest()[:15], 16)
        return self._hash

    @property
    def pad_xy(self) -> float:
        return self.pad_xy_inner + self.pad_xy_outer

    @property
    def pad_z(self) -> float:
        return self.pad_z_inner + self.pad_z_outer

    @cached_property
    def gds_component(self) -> GFComponent:
        c = Component()
        c << gf.components.extend_ports(
            self.component, length=self.extend_ports + self.pad_xy
        )
        (xmin, ymin), (xmax, ymax) = self._gds_bbox
        delta = self.pad_xy_outer
        points = [
            [xmin - delta, ymin - delta],
            [xmax + delta, ymin - delta],
            [xmax + delta, ymax + delta],
            [xmin - delta, ymax + delta],
        ]
        c.add_polygon(points, layer=self.wafer_layer)
        c.add_ports(self.ports)
        c.copy_child_info(self.component)
        return c

    @cached_property
    def _gds_bbox(self) -> tuple[tuple[float, float], tuple[float, float]]:
        c = gf.components.extend_ports(
            self.component, length=self.extend_ports + self.pad_xy_inner
        )
        unchanged = np.isclose(
            np.abs(np.round(c.bbox_np() - self.component.bbox_np(), 3)), 0
        )
        bbox = (
            c.bbox_np() + unchanged * np.array([[-1, -1], [1, 1]]) * self.pad_xy_inner
        )
        return tuple(map(tuple, bbox))

    @cached_property
    def ports(self) -> tuple[gf.Port, ...]:
        distance = self.extend_ports + self.pad_xy_inner - self.port_offset
        ports = []
        for port in self.component.ports:
            radians = np.deg2rad(port.orientation)
            center = (
                port.center[0] + distance * np.cos(radians),
                port.center[1] + distance * np.sin(radians),
            )
            ports.append(gf.Port(port=port, center=center))
        return tuple(ports)

    @computed_field
    @cached_property
    def polygons(self) -> dict[str, AnyRegion]:
        return cleanup_component(
            self.gds_component, self.layer_stack, round_tol=3, simplify_tol=1e-3
        )

    @cached_property
    def geometry_layers(self) -> dict[str, LayerLevel]:
        layers = {
            k: v
            for k, v in self.layer_stack.layers.items()
            if not self.polygons[k].is_empty()
            and v.zmin is not None
            and v.thickness is not None
        }

        layers = dict(sorted(layers.items(), key=lambda x: x[1].zmin + x[1].thickness))
        return dict(tuple(layers.items())[slice(*self.slice_stack)])

    @property
    def xmin(self) -> float:
        return self._gds_bbox[0][0]

    @property
    def xmax(self) -> float:
        return self._gds_bbox[1][0]

    @property
    def ymin(self) -> float:
        return self._gds_bbox[0][1]

    @property
    def ymax(self) -> float:
        return self._gds_bbox[1][1]

    @cached_property
    def zmin(self) -> float:
        return (
            min(
                min(layer.zmin, layer.zmin + layer.thickness)
                for layer in self.geometry_layers.values()
            )
            - self.pad_z_inner
        )

    @cached_property
    def zmax(self) -> float:
        return (
            max(
                max(layer.zmin, layer.zmin + layer.thickness)
                for layer in self.geometry_layers.values()
            )
            + self.pad_z_inner
        )

    @property
    def bbox(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return (*self._gds_bbox[0], self.zmin), (*self._gds_bbox[1], self.zmax)

    @property
    def center(self) -> tuple[float, float, float]:
        return tuple(np.mean(self.bbox, axis=0))

    @property
    def size(self) -> tuple[float, float, float]:
        return tuple(np.squeeze(np.diff(self.bbox, axis=0)))

    @cached_property
    def bottom_layer(self) -> str:
        return min(
            self.geometry_layers.items(),
            key=lambda item: min([item[1].zmin, item[1].zmin + item[1].thickness]),
        )[0]

    @cached_property
    def top_layer(self) -> str:
        return max(
            self.geometry_layers.items(),
            key=lambda item: max([item[1].zmin, item[1].zmin + item[1].thickness]),
        )[0]

    @cached_property
    def device_layers(self) -> tuple[str, ...]:
        component_layers = {tuple(layer) for layer in self.component.layers}
        layers = []
        for name, level in self.layer_stack.layers.items():
            try:
                layer = resolve_layer_tuple(level)
            except (KeyError, TypeError, ValueError):
                layer = level.layer
            if layer in component_layers:
                layers.append(name)
        return tuple(layers)

    @cached_property
    def port_names(self) -> tuple[str, ...]:
        return tuple(p.name for p in self.ports)

    @cached_property
    def port_centers(self) -> tuple[tuple[float, float, float], ...]:
        return tuple(self.get_port_center(p) for p in self.ports)

    def get_port_center(self, port: gf.Port) -> tuple[float, float, float]:
        layers = self.get_port_layers(port)
        return (
            *port.center,
            np.mean([self.get_layer_center(layer)[2] for layer in layers]),
        )

    def get_port_layers(self, port: gf.Port) -> tuple[str, ...]:
        port_layer = tuple(port.layer)
        layer_name = get_layer_name(port_layer)
        if "_intent" in layer_name:
            layer_name = layer_name.replace("_intent", "")

        derived_layers = []
        for l_name, level in self.layer_stack.layers.items():
            candidates = []
            if isinstance(level.layer, LogicalLayer):
                candidates.append(level.layer.layer)
            elif not isinstance(level.layer, DerivedLayer):
                candidates.append(level.layer)
            if isinstance(level.derived_layer, LogicalLayer):
                candidates.append(level.derived_layer.layer)
            for candidate in candidates:
                try:
                    if resolve_layer_tuple(candidate) == port_layer:
                        derived_layers.append(l_name)
                        break
                except (KeyError, TypeError, ValueError):
                    if layer_name and layer_name in str(candidate):
                        derived_layers.append(l_name)
                        break

        return tuple(derived_layers)

    def get_layer_bbox(
        self, layername: str
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        layer = self.layer_stack[layername]
        (xmin, ymin), (xmax, ymax) = region_bounds_um(
            self.polygons[layername], dbu=self.gds_component.kcl.dbu
        )
        zmin, zmax = sorted([layer.zmin, layer.zmin + layer.thickness])

        if layername == self.bottom_layer:
            zmin -= self.pad_z
        if layername == self.top_layer:
            zmax += self.pad_z

        return (xmin, ymin, zmin), (xmax, ymax, zmax)

    def get_layer_center(self, layername: str) -> tuple[float, float, float]:
        bbox = self.get_layer_bbox(layername)
        return tuple(np.mean(bbox, axis=0))
