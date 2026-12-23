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
    assert "R1_1K" in graph.nodes
    assert not any(str(node).startswith(".") for node in graph.nodes)
    assert set(graph.neighbors("x1_SUB")) == {"a", "b"}


def test_graph_filters_top_cell() -> None:
    text = ".SUBCKT top a b\nX1 a b sub\n.ENDS\n"
    reader = NetlistSpiceReaderDelegate()
    assert "x1_SUB" in _graph_from_spice(text, reader, top_cell="top")
    assert len(_graph_from_spice(text, reader, top_cell="other")) == 0
