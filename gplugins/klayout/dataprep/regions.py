"""Region dataprep helpers for KLayout layouts."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import klayout.db as kdb
from gdsfactory.typings import PathType


def size(region: kdb.Region, offset: float, dbu: float = 1e3) -> kdb.Region:
    return region.dup().size(int(offset * dbu))


def boolean_or(region1: kdb.Region, region2: kdb.Region) -> kdb.Region:
    return region1.__or__(region2)


def boolean_not(region1: kdb.Region, region2: kdb.Region) -> kdb.Region:
    return kdb.Region.__sub__(region1, region2)


def copy(region: kdb.Region) -> kdb.Region:
    return region.dup()


def _is_layer(value: Any) -> bool:
    try:
        layer, datatype = value
    except Exception:
        return False
    return isinstance(layer, int) and isinstance(datatype, int)


def _assert_is_layer(value: Any) -> None:
    if not _is_layer(value):
        raise ValueError(f"Layer must be a tuple of two integers. Got {value!r}")


class Region(kdb.Region):
    def __iadd__(self, offset: float | int) -> Region:
        """Adds an offset to the layer."""
        return size(self, offset)

    def __isub__(self, offset: float | int) -> Region:
        """Adds an offset to the layer."""
        return size(self, -offset)

    def __add__(self, element: float | int | kdb.Region) -> Region:
        """Adds an element to the region."""
        if isinstance(element, float | int):
            return size(self, element)
        if isinstance(element, kdb.Region):
            return boolean_or(self, element)
        raise ValueError(f"Cannot add type {type(element)} to region")

    def __sub__(self, element: float | int | kdb.Region) -> Region:
        """Subtracts an element from the region."""
        if isinstance(element, float | int):
            return size(self, -element)
        if isinstance(element, kdb.Region):
            return boolean_not(self, element)
        raise ValueError(f"Cannot subtract type {type(element)} from region")

    def copy(self) -> Region:
        return self.dup()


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
        self.lib = kdb.Layout()
        self.lib.read(self.gdspath)
        self.top_cell = (
            self.lib.cell(cell_name) if cell_name else self.lib.top_cell()
        )
        self.layout = self.top_cell
        self.cell = self.top_cell
        self.regions: dict[tuple[int, int], Region] = {}

    def __getitem__(self, layer: tuple[int, int]) -> Region:
        """Gets a layer from the collection."""
        _assert_is_layer(layer)
        if layer in self.regions:
            return self.regions[layer]
        region = Region()
        layer_index = self.lib.layer(layer[0], layer[1])
        region.insert(self.top_cell.begin_shapes_rec(layer_index))
        region.merge()
        self.regions[layer] = region
        return region

    def __setitem__(self, layer: tuple[int, int], region: Region) -> None:
        """Sets a layer in the collection."""
        _assert_is_layer(layer)
        self.regions[layer] = region

    def __contains__(self, item: tuple[int, int]) -> bool:
        """Checks if the layout contains the given layer."""
        _assert_is_layer(item)
        return any(
            (self.lib.get_info(index).layer, self.lib.get_info(index).datatype)
            == item
            for index in self.lib.layer_indexes()
        )

    def write_gds(
        self,
        gdspath: PathType | None = None,
        top_cell_name: str | None = None,
        keep_original: bool = True,
        save_options: kdb.SaveLayoutOptions | None = None,
    ) -> None:
        """Write gds.

        Args:
            gdspath: output gds path.
            top_cell_name: name to use for the top cell of the output library.
            keep_original: if True, keeps all original cells (and hierarchy, to the extent possible) in the output. If false, only explicitly defined layers are output.
            save_options: if provided, specified KLayout SaveLayoutOptions are used when writing the GDS.
        """
        outpath = (
            Path(gdspath)
            if gdspath is not None
            else Path(tempfile.gettempdir()) / "out.gds"
        )
        output = kdb.Layout()
        if keep_original:
            output.read(self.gdspath)
            top = (
                output.cell(top_cell_name)
                if top_cell_name and output.cell(top_cell_name)
                else output.top_cell()
            )
        else:
            output.dbu = self.lib.dbu
            top = output.create_cell(
                top_cell_name or self.top_cell.name or "TOP"
            )
        for layer, region in self.regions.items():
            layer_index = output.layer(layer[0], layer[1])
            top.shapes(layer_index).clear()
            top.shapes(layer_index).insert(region)
        if save_options is not None:
            output.write(str(outpath), save_options)
        else:
            output.write(str(outpath))

    def plot(self) -> kdb.Cell:
        """Plot regions."""
        return self.cell

    def get_kcell(
        self, keep_original: bool = True, cellname: str = "Unnamed"
    ) -> kdb.Cell:
        """Returns a KLayout cell holding the explicit regions."""
        output = kdb.Layout()
        output.dbu = self.lib.dbu
        cell = output.create_cell(cellname)
        for layer, region in self.regions.items():
            layer_index = output.layer(layer[0], layer[1])
            cell.shapes(layer_index).insert(region)
        return cell

    def show(self, gdspath: PathType | None = None, **kwargs: Any) -> None:
        """Show gds in klayout."""
        import gdsfactory as gf

        self.write_gds(gdspath, **kwargs)
        gf.show(
            gdspath
            if gdspath is not None
            else Path(tempfile.gettempdir()) / "out.gds"
        )

    def __delattr__(self, element) -> None:
        """Deletes a layer from the collection."""
        setattr(self, element, Region())
