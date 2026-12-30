from gplugins.klayout.netlist_graph import _graph_from_spice
from gplugins.klayout.netlist_spice_reader import (
    GdsfactorySpiceReader,
    NetlistSpiceReaderDelegate,
)


def test_graph_ignores_directives_and_comments() -> None:
    graph = _graph_from_spice(
        "* netlist\n"
        ".SUBCKT top a b\n"
        "X1 a b sub $ comment\n"
        "R1 a b 1k\n"
        ".MODEL nch NMOS(level=1)\n"
        ".ENDS\n",
        GdsfactorySpiceReader(components_as_devices=["sub"]),
    )
    assert "x1_SUB" in graph.nodes
    assert graph.nodes["R1"]["R"] == 1000
    assert not any(str(node).startswith(".") for node in graph.nodes)
    assert set(graph.neighbors("x1_SUB")) == {"a", "b"}


def test_graph_filters_top_cell() -> None:
    text = ".SUBCKT top a b\nX1 a b sub\n.ENDS\n"
    reader = NetlistSpiceReaderDelegate()
    assert "x1_SUB" in _graph_from_spice(text, reader, top_cell="top")
    assert len(_graph_from_spice(text, reader, top_cell="other")) == 0


def test_repeated_subcircuit_has_private_nets() -> None:
    text = """
.SUBCKT branch p n
R1 p mid 1k
R2 mid n 1k
.ENDS
.SUBCKT top a b
X1 a 0 branch
X2 b 0 branch
.ENDS
"""
    for top in (None, "top"):
        graph = _graph_from_spice(text, NetlistSpiceReaderDelegate(), top)
        assert [data["R"] for _, data in graph.nodes(data=True) if "R" in data] == [
            1000
        ] * 4
        assert set(graph.neighbors("X1/mid")) == {"X1/R1", "X1/R2"}
        assert set(graph.neighbors("X2/mid")) == {"X2/R1", "X2/R2"}
        assert set(graph.neighbors("0")) == {"X1/R2", "X2/R2"}
        assert set(graph.neighbors("a")) == {"X1/R1"}
