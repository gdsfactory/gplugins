"""Small layout-to-netlist model built on gdsfactory's Rust geometry kernel."""

from __future__ import annotations

import gdsfactory as gf
from gdsfactory._gdsf import kernel

from gplugins.common.utils.regions import (
    component_layer_region,
    point_in_polygon,
    points_to_um,
    region_contains_point,
    representative_point,
)


class Net:
    """A net in an extracted netlist."""

    def __init__(self, name: str | None, index: int) -> None:
        self.name = name
        self.index = index

    def expanded_name(self) -> str:
        return self.name if self.name is not None and self.name != "" else f"${self.index}"

    def spice_name(self) -> str:
        name = self.expanded_name()
        return name.replace("$", "")

    def __repr__(self) -> str:
        return f"Net({self.expanded_name()!r})"


class SubCircuit:
    """A cell instance in a circuit."""

    def __init__(
        self,
        name: str,
        circuit_ref: Circuit,
        connections: list[Net],
    ) -> None:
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
        self.name = name


class Circuit:
    """A circuit with nets, pins, subcircuits and optional devices."""

    def __init__(self, name: str, netlist: Netlist | None = None) -> None:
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
        return f"Circuit({self.name!r})"


def _transform_point(point: tuple[float, float], instance) -> tuple[float, float]:
    x, y = point
    if instance.mirrored:
        y = -y
    angle = instance.angle * 3.141592653589793 / 180.0
    cos_a = __import__("math").cos(angle)
    sin_a = __import__("math").sin(angle)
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
            child_transform = lambda point, inst=instance: _transform_point(point, inst)
        else:
            child_transform = lambda point, inst=instance, parent=transform: parent(
                _transform_point(point, inst)
            )
        labels.extend(_collect_labels(instance.cell, child_transform))
    return labels


def _collect_cells(component: gf.Component, cells: dict[str, gf.Component]) -> None:
    if component.name in cells:
        return
    cells[component.name] = component
    for instance in component.insts:
        _collect_cells(instance.cell, cells)


def _layer_groups(
    component: gf.Component,
) -> list[set[tuple[int, int]]]:
    layer_tuples = [tuple(layer) for layer in component.layers]
    layer_by_name: dict[str, set[tuple[int, int]]] = {}
    for name, spec in gf.get_technology().layers.items():
        layer_by_name.setdefault(name, set()).add(gf.get_layer_tuple(spec))

    parent = {layer: layer for layer in layer_tuples}

    def find(layer: tuple[int, int]) -> tuple[int, int]:
        while parent[layer] != layer:
            parent[layer] = parent[parent[layer]]
            layer = parent[layer]
        return layer

    def union(first: tuple[int, int], second: tuple[int, int]) -> None:
        first_root, second_root = find(first), find(second)
        if first_root != second_root:
            parent[second_root] = first_root

    for layer_a, layer_via, layer_b in gf.get_technology().connectivity:
        for name_a, name_b in ((layer_a, layer_via), (layer_via, layer_b)):
            for first in layer_by_name.get(name_a, ()):
                for second in layer_by_name.get(name_b, ()):
                    if first in parent and second in parent:
                        union(first, second)

    groups: dict[tuple[int, int], set[tuple[int, int]]] = {}
    for layer in layer_tuples:
        groups.setdefault(find(layer), set()).add(layer)
    return list(groups.values())


def _components(component: gf.Component):
    dbu = component.kcl.dbu
    regions = [
        component_layer_region(component, layer, dbu=dbu)
        for layer in component.layers
    ]
    if not regions:
        return []
    groups = _layer_groups(component)
    layer_to_group = {layer: group for group in groups for layer in group}
    combined_by_group: dict[int, kernel.Region] = {}
    for layer, region in zip(component.layers, regions, strict=True):
        group = layer_to_group.get(tuple(layer), {tuple(layer)})
        key = id(group)
        previous = combined_by_group.get(key)
        combined_by_group[key] = region if previous is None else previous | region
    polygons = []
    for region in combined_by_group.values():
        merged = region.merged()
        polygons.extend(merged.each())
    return polygons


def _polygon_point(polygon: kernel.Polygon, dbu: float) -> tuple[float, float]:
    outer = points_to_um(polygon.outer.points(), dbu)
    holes = [points_to_um(hole.points(), dbu) for hole in polygon.holes]
    return representative_point(outer, holes)


class Netlist:
    """A small hierarchical netlist."""

    def __init__(self, top_name: str | None = None) -> None:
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
        return self

    def dup(self) -> Netlist:
        return self

    def write(self, path, writer=None) -> None:
        from pathlib import Path

        Path(path).write_text(self.to_spice())

    def to_s(self) -> str:
        lines = []
        for circuit in self.each_circuit_bottom_up():
            pins = " ".join(net.expanded_name() for net in circuit._pins)
            lines.append(f"circuit {circuit.name} ({pins});")
            for sub in circuit.each_subcircuit():
                connections = ", ".join(
                    f"'{net.expanded_name()}'" for net in sub._connections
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
            for net in circuit._pins:
                lines.append("+ " + str(net.expanded_name()))
            for index, sub in enumerate(circuit.each_subcircuit(), 1):
                lines.append(f"x{index}")
                connections = " ".join(
                    str(net.expanded_name()) for net in sub._connections
                )
                lines.append("+ " + connections)
                lines.append("+ " + sub.circuit_ref().name)
            lines.append(".ENDS")
        return "\n".join(lines) + "\n"


class LayoutToNetlist:
    """Holds an extracted netlist and writes it as SPICE."""

    def __init__(self, netlist: Netlist) -> None:
        self._netlist = netlist

    def netlist(self) -> Netlist:
        return self._netlist

    def write_l2n(self, path) -> None:
        from pathlib import Path

        Path(path).write_text(self._netlist.to_spice())


def extract_netlist(component: gf.Component, include_labels: bool = True) -> Netlist:
    """Extract a hierarchical netlist from a component using kernel connectivity."""
    cells: dict[str, gf.Component] = {}
    _collect_cells(component, cells)
    netlist = Netlist(top_name=component.name)
    circuits: dict[str, Circuit] = {}
    components_by_cell: dict[str, list[kernel.Polygon]] = {}

    for name, cell in cells.items():
        circuit = Circuit(name, netlist)
        netlist.add_circuit(circuit)
        circuits[name] = circuit
        polygons = _components(cell)
        components_by_cell[name] = polygons
        dbu = cell.kcl.dbu
        labels = _collect_labels(cell) if include_labels else []
        label_names_by_polygon: dict[int, list[str]] = {}
        for text, _layer, point in labels:
            for index, polygon in enumerate(polygons):
                outer = points_to_um(polygon.outer.points(), dbu)
                holes = [points_to_um(hole.points(), dbu) for hole in polygon.holes]
                if point_in_polygon(point, outer, holes):
                    label_names_by_polygon.setdefault(index, []).append(text)
                    break
        for index, _polygon in enumerate(polygons):
            names = label_names_by_polygon.get(index)
            net = circuit.add_net(",".join(sorted(names)) if names else None)
            if name != component.name:
                circuit.add_pin(net)

    for name, cell in cells.items():
        circuit = circuits[name]
        parent_nets = list(circuit._nets)
        parent_polygons = components_by_cell[name]
        dbu = cell.kcl.dbu
        for index, instance in enumerate(cell.insts, 1):
            child_name = instance.cell.name
            child_circuit = circuits.get(child_name)
            if child_circuit is None:
                continue
            connections: list[Net] = []
            child_polygons = components_by_cell[child_name]
            for child_net, child_polygon in zip(
                child_circuit._nets, child_polygons, strict=True
            ):
                point = _transform_point(
                    _polygon_point(child_polygon, instance.cell.kcl.dbu), instance
                )
                mapped = None
                for parent_net, parent_polygon in zip(
                    parent_nets, parent_polygons, strict=True
                ):
                    outer = points_to_um(parent_polygon.outer.points(), dbu)
                    holes = [
                        points_to_um(hole.points(), dbu)
                        for hole in parent_polygon.holes
                    ]
                    if point_in_polygon(point, outer, holes):
                        mapped = parent_net
                        break
                connections.append(mapped if mapped is not None else parent_nets[0] if parent_nets else circuit.add_net())
            if connections:
                circuit.add_subcircuit(
                    SubCircuit(f"${index}", child_circuit, connections)
                )
    return netlist
