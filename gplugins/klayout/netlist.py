"""Small layout-to-netlist model built on gdsfactory's Rust geometry kernel."""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping

import gdsfactory as gf
from gdsfactory._gdsf import kernel

from gplugins.common.utils.regions import (
    component_layer_region,
    region_contains_point,
    region_to_polygons,
    representative_point,
)


class Net:
    """A net in an extracted netlist."""

    def __init__(self, name: str | None, index: int) -> None:
        """Initializes the net.

        Args:
            name: optional net name.
            index: net index used for unnamed nets.
        """
        self.name = name
        self.index = index

    def expanded_name(self) -> str:
        return (
            self.name if self.name is not None and self.name != "" else f"${self.index}"
        )

    def spice_name(self) -> str:
        name = self.expanded_name()
        return name.replace("$", "")

    def __repr__(self) -> str:
        """Returns a readable representation of the net."""
        return f"Net({self.expanded_name()!r})"


class SubCircuit:
    """A cell instance in a circuit."""

    def __init__(
        self,
        name: str,
        circuit_ref: Circuit,
        connections: list[Net],
    ) -> None:
        """Initializes the subcircuit.

        Args:
            name: instance name.
            circuit_ref: referenced circuit.
            connections: nets connected to the referenced circuit pins.
        """
        self.name = name
        self._circuit_ref = circuit_ref
        self._connections = connections

    def expanded_name(self) -> str:
        return self.name

    def circuit_ref(self) -> Circuit:
        return self._circuit_ref

    def net_for_pin(self, pin_id: int) -> Net:
        return self._connections[pin_id]

    def property_keys(self) -> list[str]:
        return []

    def property(self, name: str) -> None:
        return None


class Device:
    """Placeholder for SPICE devices when present."""

    def __init__(self, name: str, device_class: DeviceClass, nets: list[Net]) -> None:
        """Initializes the device.

        Args:
            name: device instance name.
            device_class: device class with terminal definitions.
            nets: nets connected to the device terminals.
        """
        self.name = name
        self._device_class = device_class
        self._nets = nets

    def device_class(self) -> DeviceClass:
        return self._device_class

    def expanded_name(self) -> str:
        return self.name

    def net_for_terminal(self, terminal: str) -> Net | None:
        index = self._device_class.terminal_names().index(terminal)
        return self._nets[index] if index < len(self._nets) else None

    def parameter(self, name: str):
        return self._device_class.parameters.get(name, 0)


class DeviceClass:
    """Device class for parsed SPICE elements."""

    def __init__(self, name: str) -> None:
        """Initializes the device class.

        Args:
            name: device class name.
        """
        self.name = name
        self.parameters: dict[str, object] = {}
        self.terminals: list[str] = []

    def parameter_definitions(self):
        return [SimpleNamed(name) for name in self.parameters]

    def terminal_definitions(self):
        return [SimpleNamed(name) for name in self.terminals]

    def terminal_names(self) -> list[str]:
        return self.terminals


class SimpleNamed:
    """A named entry exposed by a device class."""

    def __init__(self, name: str) -> None:
        """Initializes the named entry.

        Args:
            name: entry name.
        """
        self.name = name


class Circuit:
    """A circuit with nets, pins, subcircuits and optional devices."""

    def __init__(self, name: str, netlist: Netlist | None = None) -> None:
        """Initializes the circuit.

        Args:
            name: circuit name.
            netlist: owning netlist.
        """
        self.name = name
        self._netlist = netlist
        self._nets: list[Net] = []
        self._pins: list[Net] = []
        self._subcircuits: list[SubCircuit] = []
        self._devices: list[Device] = []

    def add_net(self, name: str | None = None) -> Net:
        net = Net(name, len(self._nets) + 1)
        self._nets.append(net)
        return net

    def add_pin(self, net: Net) -> None:
        self._pins.append(net)

    def add_subcircuit(self, subcircuit: SubCircuit) -> None:
        self._subcircuits.append(subcircuit)

    def add_device(self, device: Device) -> None:
        self._devices.append(device)

    def pin_count(self) -> int:
        return len(self._pins)

    def net_for_pin(self, pin_id: int) -> Net:
        return self._pins[pin_id]

    def each_pin(self):
        return iter(self._pins)

    def each_net(self):
        return iter(self._nets)

    def each_subcircuit(self):
        return iter(self._subcircuits)

    def each_device(self):
        return iter(self._devices)

    def property_keys(self) -> list[str]:
        return []

    def property(self, name: str) -> None:
        return None

    def __repr__(self) -> str:
        """Returns a readable representation of the circuit."""
        return f"Circuit({self.name!r})"


def _transform_point(point: tuple[float, float], instance) -> tuple[float, float]:
    x, y = point
    if instance.mirrored:
        y = -y
    angle = math.radians(instance.angle)
    cos_a = math.cos(angle)
    sin_a = math.sin(angle)
    return (
        x * cos_a - y * sin_a + instance.origin[0],
        x * sin_a + y * cos_a + instance.origin[1],
    )


def _collect_labels(component: gf.Component, transform=None):
    labels = []
    for label in component.get_labels():
        point = (label.x, label.y)
        if transform is not None:
            point = transform(point)
        labels.append((label.string, tuple(label.layer), point))
    for instance in component.insts:
        if transform is None:

            def child_transform(point, inst=instance):
                return _transform_point(point, inst)
        else:

            def child_transform(point, inst=instance, parent=transform):
                return parent(_transform_point(point, inst))

        labels.extend(_collect_labels(instance.cell, child_transform))
    return labels


def _collect_cells(component: gf.Component, cells: dict[str, gf.Component]) -> None:
    if component.name in cells:
        return
    cells[component.name] = component
    for instance in component.insts:
        _collect_cells(instance.cell, cells)


def _resolve_connectivity_layer(
    spec: object, symbols: Mapping[str, object]
) -> tuple[int, int]:
    if isinstance(spec, str) and spec in symbols:
        spec = symbols[spec]
    if isinstance(spec, int):
        return spec, 0
    if (
        isinstance(spec, tuple | list)
        and len(spec) == 2
        and all(isinstance(value, int) for value in spec)
    ):
        return int(spec[0]), int(spec[1])
    return tuple(gf.get_layer_tuple(spec))


def _connectivity_pairs() -> list[tuple[tuple[int, int], tuple[int, int]]]:
    connectivity = gf.get_technology().connectivity
    symbols: Mapping[str, object] = {}
    rules = connectivity
    if isinstance(connectivity, Mapping):
        symbols = connectivity.get("symbols", {})
        rules = connectivity.get("rules", ())

    pairs: list[tuple[tuple[int, int], tuple[int, int]]] = []
    for rule in rules or ():
        try:
            if isinstance(rule, Mapping):
                first = _resolve_connectivity_layer(rule["first"], symbols)
                second = _resolve_connectivity_layer(rule["second"], symbols)
                via = (
                    _resolve_connectivity_layer(rule["via"], symbols)
                    if rule.get("via") is not None
                    else None
                )
            else:
                items = list(rule)
                if len(items) == 2:
                    first = _resolve_connectivity_layer(items[0], symbols)
                    second = _resolve_connectivity_layer(items[1], symbols)
                    via = None
                elif len(items) == 3:
                    first = _resolve_connectivity_layer(items[0], symbols)
                    via = _resolve_connectivity_layer(items[1], symbols)
                    second = _resolve_connectivity_layer(items[2], symbols)
                else:
                    continue
        except (KeyError, TypeError, ValueError):
            continue
        if via is not None:
            pairs.append((first, via))
            pairs.append((via, second))
        else:
            pairs.append((first, second))
    return pairs


type Conductors = dict[tuple[int, int], kernel.Region]


def _components(component: gf.Component) -> list[Conductors]:
    """Return the connected conductive components of a cell as kernel Regions."""
    dbu = component.kcl.dbu
    if len(component.insts):
        component = component.dup()
        component.flatten()
    node_layers: list[tuple[int, int]] = []
    node_regions: list[kernel.Region] = []
    node_bboxes: list[tuple[int, int, int, int]] = []
    nodes_by_layer: dict[tuple[int, int], list[int]] = {}
    for layer in component.layers:
        layer_tuple = tuple(layer)
        region = component_layer_region(component, layer_tuple, dbu=dbu)
        for polygon in region.each():
            polygon_region = kernel.Region([polygon])
            bbox = polygon_region.bbox()
            index = len(node_regions)
            node_layers.append(layer_tuple)
            node_regions.append(polygon_region)
            node_bboxes.append((bbox.left, bbox.bottom, bbox.right, bbox.top))
            nodes_by_layer.setdefault(layer_tuple, []).append(index)

    parent = list(range(len(node_regions)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first: int, second: int) -> None:
        first_root, second_root = find(first), find(second)
        if first_root != second_root:
            parent[second_root] = first_root

    for layer_a, layer_b in _connectivity_pairs():
        for first_index in nodes_by_layer.get(layer_a, ()):
            ax0, ay0, ax1, ay1 = node_bboxes[first_index]
            for second_index in nodes_by_layer.get(layer_b, ()):
                if find(first_index) == find(second_index):
                    continue
                bx0, by0, bx1, by1 = node_bboxes[second_index]
                if ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0:
                    continue
                if (
                    not node_regions[first_index]
                    .interacting(node_regions[second_index])
                    .is_empty()
                ):
                    union(first_index, second_index)

    groups: dict[int, list[int]] = {}
    for index in range(len(node_regions)):
        groups.setdefault(find(index), []).append(index)

    components: list[Conductors] = []
    for indices in groups.values():
        conductors: Conductors = {}
        for index in indices:
            layer = node_layers[index]
            if layer in conductors:
                conductors[layer] = conductors[layer] | node_regions[index]
            else:
                conductors[layer] = node_regions[index]
        components.append(conductors)
    return components


def _component_point(region: kernel.Region, dbu: float) -> tuple[float, float]:
    polygons = region_to_polygons(region, dbu)
    if not polygons:
        raise ValueError("Cannot find a representative point in an empty region")
    outer, holes = polygons[0]
    return representative_point(outer, holes)


class Netlist:
    """A small hierarchical netlist."""

    def __init__(self, top_name: str | None = None) -> None:
        """Initializes the netlist.

        Args:
            top_name: optional name of the top circuit.
        """
        self._circuits: dict[str, Circuit] = {}
        self.top_name = top_name
        self._net_counter = 0

    def add_circuit(self, circuit: Circuit) -> None:
        self._circuits[circuit.name] = circuit

    def circuit_by_name(self, name: str) -> Circuit | None:
        return self._circuits.get(name)

    def each_circuit(self):
        return iter(self._circuits.values())

    def top_circuits(self):
        if self.top_name is None:
            return list(self._circuits.values())
        return [self._circuits[self.top_name]]

    def top_circuit_count(self) -> int:
        return len(self.top_circuits())

    def top_circuit(self) -> Circuit:
        return self.top_circuits()[0]

    def _ordered(self):
        ordered = []
        visited = set()

        def visit(circuit: Circuit) -> None:
            if circuit.name in visited:
                return
            visited.add(circuit.name)
            for subcircuit in circuit.each_subcircuit():
                visit(subcircuit.circuit_ref())
            ordered.append(circuit)

        for circuit in self.top_circuits():
            visit(circuit)
        return ordered

    def each_circuit_bottom_up(self):
        return iter(self._ordered())

    def each_circuit_top_down(self):
        return iter(reversed(self._ordered()))

    def flatten(self) -> Netlist:
        """Returns a copy of the netlist."""
        return copy.deepcopy(self)

    def dup(self) -> Netlist:
        """Returns a deep copy of the netlist."""
        return copy.deepcopy(self)

    def write(self, path, writer=None) -> None:
        from pathlib import Path

        Path(path).write_text(self.to_spice())

    def to_s(self) -> str:
        lines = []
        for circuit in self.each_circuit_bottom_up():
            pins = " ".join(net.spice_name() for net in circuit._pins)
            lines.append(f"circuit {circuit.name} ({pins});")
            for sub in circuit.each_subcircuit():
                connections = ", ".join(
                    f"'{net.spice_name()}'" for net in sub._connections
                )
                lines.append(
                    f"  subcircuit {sub.circuit_ref().name} {sub.name} ({connections});"
                )
            lines.append("end;")
        return "\n".join(lines) + "\n"

    def to_spice(self) -> str:
        lines = []
        for circuit in self.each_circuit_bottom_up():
            lines.append(".SUBCKT " + circuit.name)
            lines.extend("+ " + net.spice_name() for net in circuit._pins)
            for index, sub in enumerate(circuit.each_subcircuit(), 1):
                lines.append(f"x{index}")
                connections = " ".join(net.spice_name() for net in sub._connections)
                lines.append("+ " + connections)
                lines.append("+ " + sub.circuit_ref().name)
            lines.append(".ENDS")
        return "\n".join(lines) + "\n"


class LayoutToNetlist:
    """Holds an extracted netlist and writes it as SPICE."""

    def __init__(self, netlist: Netlist) -> None:
        """Initializes the layout-to-netlist wrapper.

        Args:
            netlist: extracted netlist.
        """
        self._netlist = netlist

    def netlist(self) -> Netlist:
        return self._netlist

    def write_l2n(self, path) -> None:
        """Write the netlist as SPICE text."""
        from pathlib import Path

        Path(path).write_text(self._netlist.to_spice())


def extract_netlist(component: gf.Component, include_labels: bool = True) -> Netlist:
    """Extract a hierarchical netlist from a component using kernel connectivity."""
    cells: dict[str, gf.Component] = {}
    _collect_cells(component, cells)
    netlist = Netlist(top_name=component.name)
    circuits: dict[str, Circuit] = {}
    components_by_cell: dict[str, list[Conductors]] = {}

    for name, cell in cells.items():
        circuit = Circuit(name, netlist)
        netlist.add_circuit(circuit)
        circuits[name] = circuit
        components = _components(cell)
        components_by_cell[name] = components
        dbu = cell.kcl.dbu
        labels = _collect_labels(cell) if include_labels else []
        label_names_by_component: dict[int, list[str]] = {}
        for text, layer, point in labels:
            matches = [
                index
                for index, regions in enumerate(components)
                if layer in regions
                and region_contains_point(regions[layer], point, dbu=dbu)
            ]
            if not matches:
                # A dedicated label layer can only identify an unambiguous net.
                matches = [
                    index
                    for index, regions in enumerate(components)
                    if any(
                        region_contains_point(region, point, dbu=dbu)
                        for region in regions.values()
                    )
                ]
            if len(matches) == 1:
                label_names_by_component.setdefault(matches[0], []).append(text)
        for index, _region in enumerate(components):
            names = label_names_by_component.get(index)
            net = circuit.add_net(",".join(sorted(names)) if names else None)
            if name != component.name:
                circuit.add_pin(net)

    for name, cell in cells.items():
        circuit = circuits[name]
        parent_nets = list(circuit._nets)
        parent_components = components_by_cell[name]
        dbu = cell.kcl.dbu
        for index, instance in enumerate(cell.insts, 1):
            child_name = instance.cell.name
            child_circuit = circuits.get(child_name)
            if child_circuit is None:
                continue
            connections: list[Net] = []
            child_components = components_by_cell[child_name]
            for child_component in child_components:
                layer, region = next(iter(child_component.items()))
                point = _transform_point(
                    _component_point(region, instance.cell.kcl.dbu),
                    instance,
                )
                mapped = None
                for parent_net, parent_component in zip(
                    parent_nets, parent_components, strict=True
                ):
                    if layer in parent_component and region_contains_point(
                        parent_component[layer], point, dbu=dbu
                    ):
                        mapped = parent_net
                        break
                if mapped is None:
                    mapped = circuit.add_net()
                connections.append(mapped)
            if connections:
                circuit.add_subcircuit(
                    SubCircuit(f"${index}", child_circuit, connections)
                )
    return netlist
