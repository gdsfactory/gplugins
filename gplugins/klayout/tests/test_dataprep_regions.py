import gdsfactory as gf
import pytest
from gdsfactory._gdsf import kernel
from gdsfactory.gpdk import LAYER

import gplugins.klayout.dataprep.regions as dp


@pytest.fixture
def mock_region() -> dp.Region:
    return dp.Region(
        kernel.Region(
            [
                kernel.Polygon([(0, 3000), (1000, 3000), (1000, 4000), (0, 4000)]),
                kernel.Polygon([(0, 1000), (3000, 1000), (3000, 4000), (0, 4000)]),
            ]
        )
    )


@pytest.fixture
def region_collection() -> dp.RegionCollection:
    c = gf.Component()
    ring = c << gf.components.coupler_ring()
    c.add_rectangle(LAYER.FLOORPLAN, ring.xmin, ring.ymin, ring.xmax, ring.ymax)
    gdspath = c.write_gds()
    return dp.RegionCollection(gdspath)


def test_size(mock_region) -> None:
    region = mock_region
    result = dp.size(region, 1)
    assert isinstance(result, dp.Region)


def test_boolean_or(mock_region) -> None:
    region1 = mock_region
    region2 = mock_region.dup()
    result = dp.boolean_or(region1, region2)
    assert isinstance(result, dp.Region)


def test_boolean_not(mock_region) -> None:
    region1 = mock_region
    region2 = mock_region.dup()
    result = dp.boolean_not(region1, region2)
    assert isinstance(result, dp.Region)


def test_copy(mock_region) -> None:
    result = dp.copy(mock_region)
    assert isinstance(result, dp.Region)


def test_region_operations(mock_region) -> None:
    r = dp.Region()
    r += 5
    assert isinstance(r, dp.Region)

    r -= 5
    assert isinstance(r, dp.Region)

    with pytest.raises(TypeError):
        _ = r + "invalid_type"
    with pytest.raises(TypeError):
        _ = r - "invalid_type"

    r1 = r + mock_region
    assert isinstance(r1, dp.Region)


def test_Region_iadd() -> None:
    region = dp.Region()
    result = region.__iadd__(10.0)
    assert isinstance(result, dp.Region)


def test_Region_isub() -> None:
    region = dp.Region()
    result = region.__isub__(10.0)
    assert isinstance(result, dp.Region)


def test_RegionCollection_init(region_collection) -> None:
    # Check if the RegionCollection was initialized properly
    assert region_collection[(1, 0)]


if __name__ == "__main__":
    import pathlib

    module = pathlib.Path(__file__).parent.absolute()

    pytest.main(["-v", "-s", module / "test_dataprep_regions.py"])


def test_region_booleans() -> None:
    a = dp.Region(kernel.Region([kernel.Polygon([(0, 0), (4, 0), (4, 2), (0, 2)])]))
    b = dp.Region(kernel.Region([kernel.Polygon([(2, 0), (6, 0), (6, 2), (2, 2)])]))
    assert (a & b).area() == 4
    assert (a | b).area() == 12
    assert (a ^ b).area() == 8
    assert a.interacting(b).area() == 8
