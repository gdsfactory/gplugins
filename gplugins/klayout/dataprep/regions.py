"""Region dataprep helpers for gdsfactory layouts."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import gdsfactory as gf
from gdsfactory._gdsf import kernel
from gdsfactory.typings import PathType

from gplugins.common.utils.regions import (
    component_from_regions,
    component_layer_region,
    region_to_polygons,
)

_UNITS_PER_UM = 1e3


def _unwrap(region: Any) -> Any:
    return region._region if isinstance(region, Region) else region


def _region_dbu(*regions: kernel.Region | Region) -> float:
    for region in regions:
        if isinstance(region, Region):
            return region.dbu
    return _UNITS_PER_UM


def size(
    region: kernel.Region | Region, offset: float, dbu: float | None = None
) -> Region:
    if dbu is None:
        dbu = _region_dbu(region)
    return Region(
        _unwrap(region).dup().sized(round(offset * dbu)),
        dbu=dbu,
    )


def boolean_or(
    region1: kernel.Region | Region, region2: kernel.Region | Region
) -> Region:
    return Region(
        _unwrap(region1) | _unwrap(region2), dbu=_region_dbu(region1, region2)
    )


def boolean_not(
    region1: kernel.Region | Region, region2: kernel.Region | Region
) -> Region:
    return Region(
        _unwrap(region1) - _unwrap(region2), dbu=_region_dbu(region1, region2)
    )


def copy(region: kernel.Region | Region) -> Region:
    return Region(_unwrap(region).dup(), dbu=_region_dbu(region))


def _is_layer(value: Any) -> bool:
    try:
        layer, datatype = value
    except Exception:
        return False
    return isinstance(layer, int) and isinstance(datatype, int)


def _assert_is_layer(value: Any) -> None:
    if not _is_layer(value):
        raise ValueError(f"Layer must be a tuple of two integers. Got {value!r}")


class Region:
    """A mutable kernel Region with micron-offset arithmetic."""

    def __init__(
        self,
        region: kernel.Region | Region | None = None,
        *,
        dbu: float | None = None,
    ) -> None:
        """Initializes the region wrapper.

        Args:
            region: kernel Region, wrapper Region, or polygon points.
            dbu: database units per micron for offset arithmetic.
        """
        if dbu is None:
            dbu = region.dbu if isinstance(region, Region) else _UNITS_PER_UM
        if isinstance(region, Region):
            self._region = region._region
        elif isinstance(region, kernel.Region):
            self._region = region
        elif region is None:
            self._region = kernel.Region()
        else:
            self._region = kernel.Region(list(region))
        self.dbu = dbu

    @property
    def region(self) -> kernel.Region:
        """The underlying Rust kernel Region."""
        return self._region

    def __bool__(self) -> bool:
        """Returns whether the region has any polygons."""
        return not self._region.is_empty()

    def __len__(self) -> int:
        """Returns the number of polygons in the region."""
        return len(self._region)

    def __iter__(self):
        """Iterates over the polygons in the region."""
        return iter(self._region)

    def __getitem__(self, index: int):
        """Returns the polygon at index."""
        return self._region[index]

    def __getattr__(self, name: str) -> Any:
        """Delegates other attributes to the kernel region."""
        if name == "_region":
            raise AttributeError(name)
        attribute = getattr(self._region, name)
        if not callable(attribute):
            return attribute

        def method(*args: Any, **kwargs: Any) -> Any:
            result = attribute(
                *(_unwrap(arg) for arg in args),
                **{key: _unwrap(arg) for key, arg in kwargs.items()},
            )
            if isinstance(result, kernel.Region):
                return Region(result, dbu=self.dbu)
            return result

        return method

    def __and__(self, other: kernel.Region | Region) -> Region:
        """Return the intersection."""
        return Region(self._region & _unwrap(other), dbu=self.dbu)

    def __or__(self, other: kernel.Region | Region) -> Region:
        """Return the union."""
        return boolean_or(self, other)

    def __xor__(self, other: kernel.Region | Region) -> Region:
        """Return the symmetric difference."""
        return Region(self._region ^ _unwrap(other), dbu=self.dbu)

    def __iadd__(self, offset: float | int) -> Region:
        """Adds an offset to the layer."""
        self._region = size(self, offset, self.dbu)._region
        return self

    def __isub__(self, offset: float | int) -> Region:
        """Subtracts an offset from the layer."""
        self._region = size(self, -offset, self.dbu)._region
        return self

    def __add__(self, element: float | int | kernel.Region | Region) -> Region:
        """Adds an element to the region."""
        if isinstance(element, float | int):
            return size(self, element, self.dbu)
        if isinstance(element, kernel.Region | Region):
            return boolean_or(self, element)
        raise ValueError(f"Cannot add type {type(element)} to region")

    def __sub__(self, element: float | int | kernel.Region | Region) -> Region:
        """Subtracts an element from the region."""
        if isinstance(element, float | int):
            return size(self, -element, self.dbu)
        if isinstance(element, kernel.Region | Region):
            return boolean_not(self, element)
        raise ValueError(f"Cannot subtract type {type(element)} from region")

    def copy(self) -> Region:
        return copy(self)


class RegionCollection:
    """A RegionCollection can load a GDS file and make layer operations on it.

    It is a dictionary of layers with Region objects.

    Args:
        gdspath: to read GDS from.
        cell_name: optional top cell name to edit (defaults to the top cell of the layout if None).
    """

    def __init__(self, gdspath: PathType, cell_name: str | None = None) -> None:
        """Initializes the RegionCollection."""
        self.gdspath = str(gdspath)
        self.cell_name = cell_name
        self.component = gf.import_gds(self.gdspath, cellname=cell_name)
        self.regions: dict[tuple[int, int], Region] = {}
        self.dbu = self.component.kcl.dbu

    def __getitem__(self, layer: tuple[int, int]) -> Region:
        """Gets a layer from the collection."""
        _assert_is_layer(layer)
        if layer in self.regions:
            return self.regions[layer]
        region = Region(
            component_layer_region(self.component, layer, dbu=self.dbu),
            dbu=round(1 / self.dbu),
        )
        self.regions[layer] = region
        return region

    def __setitem__(self, layer: tuple[int, int], region: Region) -> None:
        """Sets a layer in the collection."""
        _assert_is_layer(layer)
        self.regions[layer] = region

    def __contains__(self, item: tuple[int, int]) -> bool:
        """Checks if the layout contains the given layer."""
        _assert_is_layer(item)
        return tuple(item) in {tuple(layer) for layer in self.component.layers}

    def write_gds(
        self,
        gdspath: PathType | None = None,
        top_cell_name: str | None = None,
        keep_original: bool = True,
    ) -> Path:
        """Write gds.

        Args:
            gdspath: output gds path.
            top_cell_name: name to use for the top cell of the output library.
            keep_original: if True, keeps the original layers not explicitly set. If false, only explicitly defined layers are output.
        """
        outpath = (
            Path(gdspath)
            if gdspath is not None
            else Path(tempfile.gettempdir()) / "out.gds"
        )
        regions = {layer: region.region for layer, region in self.regions.items()}
        if keep_original:
            output = gf.import_gds(self.gdspath, cellname=self.cell_name)
            layers = [gf.get_layer_tuple(layer) for layer in self.regions]
            output.remove_layers(layers=layers, recursive=True)
            for layer, region in regions.items():
                for outer, holes in region_to_polygons(region, self.dbu):
                    output.add_polygon(outer, layer=layer, holes=holes)
        else:
            output = component_from_regions(
                regions,
                name=top_cell_name or self.component.name or "TOP",
                dbu=self.dbu,
            )
        if top_cell_name:
            output.name = top_cell_name
        output.write_gds(outpath)
        return outpath

    def plot(self) -> gf.Component:
        """Return the component with the explicit regions applied."""
        return self.get_component(keep_original=True, cellname=self.component.name)

    def get_component(
        self, keep_original: bool = True, cellname: str = "Unnamed"
    ) -> gf.Component:
        """Returns a gdsfactory Component holding the explicit regions."""
        regions = {layer: region.region for layer, region in self.regions.items()}
        if keep_original:
            component = gf.import_gds(self.gdspath, cellname=self.cell_name)
            layers = [gf.get_layer_tuple(layer) for layer in self.regions]
            component.remove_layers(layers=layers, recursive=True)
            for layer, region in regions.items():
                for outer, holes in region_to_polygons(region, self.dbu):
                    component.add_polygon(outer, layer=layer, holes=holes)
            component.name = cellname
            return component
        return component_from_regions(regions, name=cellname, dbu=self.dbu)

    def show(self, gdspath: PathType | None = None, **kwargs: Any) -> None:
        """Show gds in a viewer."""
        path = self.write_gds(gdspath)
        gf.show(path)

    def __delattr__(self, element: str) -> None:
        """Deletes a layer from the collection."""
        setattr(self, element, Region())
