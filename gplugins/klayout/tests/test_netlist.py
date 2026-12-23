import gdsfactory as gf
from gdsfactory.gpdk import LAYER

from gplugins.klayout.get_netlist import get_netlist
from gplugins.klayout.netlist import _components, extract_netlist


def test_components_require_via_between_metal_layers() -> None:
    component = gf.Component()
    component.add_polygon([(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.M1)
    component.add_polygon([(5, 5), (15, 5), (15, 15), (5, 15)], layer=LAYER.M2)
    assert len(_components(component)) == 2

    component.add_polygon([(6, 6), (9, 6), (9, 9), (6, 9)], layer=LAYER.VIA1)
    assert len(_components(component)) == 1


def test_floating_child_polygon_gets_its_own_net() -> None:
    parent = gf.Component("parent")
    child = gf.Component("child")
    child.add_polygon([(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.M1)
    child.add_polygon([(20, 0), (30, 0), (30, 10), (20, 10)], layer=LAYER.M1)
    parent.add_polygon([(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.M1)
    parent << child

    netlist = extract_netlist(parent)
    top = netlist.top_circuit()
    subcircuit = next(top.each_subcircuit())
    assert [net.index for net in subcircuit._connections] == [1, 2]


def test_spice_names_do_not_contain_dollar(tmp_path) -> None:
    component = gf.Component("dollar")
    component.add_polygon([(0, 0), (10, 0), (10, 10), (0, 10)], layer=LAYER.M1)
    netlist = get_netlist(component.write_gds(tmp_path / "dollar.gds"))
    assert "$" not in netlist.to_spice()
