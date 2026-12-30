import pytest

from gplugins.klayout.netlist_spice_reader import CalibreSpiceReader


@pytest.mark.parametrize(
    "s,element,expected_name,expected_nets",
    [
        ("1 2 POS test_model", "X", "test_model", {"1", "2", "POS"}),
        (
            "2 3 NEG test_model2 $ This is a comment",
            "X",
            "test_model2",
            {"2", "3", "NEG"},
        ),
        (
            "5 4 some_elem some_variable=1 $ This is a comment",
            "X",
            "some_elem",
            {"5", "4"},
        ),
    ],
)
def test_CalibreSpiceReader(
    s: str, element: str, expected_name: str, expected_nets: set[str]
) -> None:
    reader = CalibreSpiceReader()
    parsed = reader.parse_element(s, element)
    assert set(parsed.net_names) == expected_nets
    assert parsed.model_name == expected_name.upper()


@pytest.mark.parametrize(
    "s,element,expected_name,expected_nets",
    [
        ("a b 1k", "R", "", {"a", "b"}),
        ("d g s b nch W=2u L=1e-6", "M", "NCH", {"d", "g", "s", "b"}),
        ("c b e npn", "Q", "NPN", {"c", "b", "e"}),
    ],
)
def test_parse_non_subcircuit_elements(
    s: str, element: str, expected_name: str, expected_nets: set[str]
) -> None:
    reader = CalibreSpiceReader()
    parsed = reader.parse_element(s, element)
    assert set(parsed.net_names) == expected_nets
    assert parsed.model_name == expected_name
    assert parsed.parameters.get("W") in (None, 2e-6)


@pytest.mark.parametrize(
    "kind,value,expected", [("R", "1k", 1000), ("C", "5p", 5e-12), ("L", "3n", 3e-9)]
)
def test_passive_value(kind: str, value: str, expected: float) -> None:
    parsed = CalibreSpiceReader().parse_element(f"a b {value}", kind)
    assert parsed.parameters[kind] == pytest.approx(expected, rel=1e-12, abs=0)
