import hashlib
import re
from abc import ABC, abstractmethod
from collections.abc import MutableMapping, Sequence
from dataclasses import dataclass, field
from typing import Any

_NON_SUBCIRCUIT_NET_COUNTS = {
    "B": 2,
    "C": 2,
    "D": 2,
    "E": 4,
    "F": 2,
    "G": 4,
    "H": 2,
    "I": 2,
    "J": 3,
    "L": 2,
    "M": 4,
    "Q": 3,
    "R": 2,
    "S": 4,
    "V": 2,
    "W": 2,
}

_SPICE_SUFFIXES = {
    "f": 1e-15,
    "p": 1e-12,
    "n": 1e-9,
    "u": 1e-6,
    "m": 1e-3,
    "k": 1e3,
    "meg": 1e6,
    "g": 1e9,
    "t": 1e12,
}


def _parse_number(value: str) -> Any:
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    for suffix in sorted(_SPICE_SUFFIXES, key=len, reverse=True):
        if value.lower().endswith(suffix):
            try:
                return float(value[: -len(suffix)]) * _SPICE_SUFFIXES[suffix]
            except ValueError:
                break
    return value


@dataclass
class ParsedElement:
    """Parsed SPICE element fields used by the graph builders."""

    net_names: list[str] = field(default_factory=list)
    model_name: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)


class NetlistSpiceReaderDelegateWithStrings(ABC):
    """A SPICE reader delegate supporting string device parameters through a hash map."""

    @property
    @abstractmethod
    def integer_to_string_map(self) -> MutableMapping[int, str]:
        pass


class NetlistSpiceReaderDelegate:
    """A small pure-Python SPICE element parser."""

    n_nodes: int = 0

    def wants_subcircuit(self, name: str) -> bool:
        return False

    def parse_element(self, s: str, element: str) -> ParsedElement:
        if "$" in s:
            s, *_ = s.split("$")
        tokens = s.split()
        parameters: dict[str, Any] = {}
        remaining: list[str] = []
        for token in tokens:
            if "=" in token:
                key, value = token.split("=", 1)
                parameters[key] = _parse_number(value)
            else:
                remaining.append(token)
        element = element.upper()
        if element == "X":
            if not remaining:
                return ParsedElement([], "", parameters)
            model_name = remaining[-1].upper()
            net_names = remaining[:-1]
        else:
            net_count = _NON_SUBCIRCUIT_NET_COUNTS.get(element, 2)
            net_names = remaining[:net_count]
            model_tokens = remaining[net_count:]
            if element in {"R", "C", "L"} and model_tokens:
                value = _parse_number(model_tokens[0])
                if isinstance(value, int | float):
                    parameters[element] = value
                    model_tokens = model_tokens[1:]
            model_name = model_tokens[-1].upper() if model_tokens else ""
        return ParsedElement(
            net_names=net_names, model_name=model_name, parameters=parameters
        )


class NoCommentReader(NetlistSpiceReaderDelegate):
    """SPICE reader without comments after $. This allows checking the netlist for HSPICE."""

    n_nodes: int = 0

    def parse_element(self, s: str, element: str) -> ParsedElement:
        if "$" in s:
            s, *_ = s.split("$")
        parsed = super().parse_element(s, element)
        parsed.model_name = f"{parsed.model_name}_{self.n_nodes}"
        self.n_nodes += 1
        return parsed


class CalibreSpiceReader(
    NetlistSpiceReaderDelegate, NetlistSpiceReaderDelegateWithStrings
):
    """SPICE reader for Calibre LVS extraction output."""

    n_nodes: int = 0
    calibre_location_pattern: str = r"\$X=(-?\d+) \$Y=(-?\d+)"

    def __init__(self) -> None:
        """Initializes the reader."""
        self._integer_to_string_map: MutableMapping[int, str] = {}

    @property
    def integer_to_string_map(self) -> MutableMapping[int, str]:
        return self._integer_to_string_map

    @integer_to_string_map.setter
    def integer_to_string_map(self, value: MutableMapping[int, str]) -> None:
        self._integer_to_string_map = value

    def wants_subcircuit(self, name: str) -> bool:
        """Model all SPICE models that start with `WG` as devices in order to support parameters."""
        return "WG" in name

    def parse_element(self, s: str, element: str) -> ParsedElement:
        if element != "X":
            s = re.sub(r"\$\[([^\]]+)\]", r"\1", s)
        x_value = y_value = None
        if "$" in s:
            if location_matches := re.search(self.calibre_location_pattern, s):
                x_value, y_value = (int(e) / 1000 for e in location_matches.group(1, 2))
            s, *_ = s.split(" $")
        parsed = super().parse_element(s, element)
        parsed.parameters |= {"x": x_value, "y": y_value}
        self.n_nodes += 1
        return parsed

    @staticmethod
    def hash_str_to_int(s: str) -> int:
        return int(hashlib.shake_128(s.encode()).hexdigest(4), 16)

    def write_str_property_as_int(self, value: str) -> int:
        hashed_value = CalibreSpiceReader.hash_str_to_int(value)
        self.integer_to_string_map[hashed_value] = value
        return hashed_value


class GdsfactorySpiceReader(CalibreSpiceReader):
    """SPICE reader for gdsfactory-extracted netlists.

    By default, all netlist elements are treated as devices if a corresponding component name is found in `gdsfactory.components.__all__`.
    You should specify the components not to be considered as devices but as subcircuits
    with the `components_as_subcircuits` argument upon initialization.
    """

    def __init__(
        self,
        components_as_subcircuits: Sequence[str] | None = None,
        components_as_devices: Sequence[str] | None = None,
    ) -> None:
        """Initializes the reader.

        Args:
            components_as_subcircuits: component names kept as subcircuits.
            components_as_devices: component names parsed as devices. Defaults to all gdsfactory components.
        """
        super().__init__()
        if components_as_devices is None:
            import gdsfactory as gf

            components_as_devices = gf.components.__all__
        self.components_as_subcircuits = [
            cell.casefold() for cell in (components_as_subcircuits or [])
        ]
        self.components_as_devices = [cell.casefold() for cell in components_as_devices]

    def wants_subcircuit(self, name: str) -> bool:
        """Model all basic gdsfactory components as devices in order to support parameters."""
        return all(
            cell not in name.casefold() for cell in self.components_as_subcircuits
        ) and (
            any(cell in name.casefold() for cell in self.components_as_devices)
            or super().wants_subcircuit(name)
        )
