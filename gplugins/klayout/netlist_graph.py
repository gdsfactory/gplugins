import itertools
from pathlib import Path
from typing import Any

import networkx as nx
from gdsfactory import logger
from gdsfactory.typings import PathType

from gplugins.klayout.netlist import Netlist
from gplugins.klayout.netlist_spice_reader import (
    GdsfactorySpiceReader,
    NetlistSpiceReaderDelegate,
    NetlistSpiceReaderDelegateWithStrings,
    ParsedElement,
)


def _get_device_name(device: Any) -> str:
    """Get a unique name for a ``Device`` instance."""
    return f"{device.device_class().name}_{device.expanded_name()}"


def netlist_to_networkx(
    netlist: Netlist,
    include_labels: bool = True,
    top_cell: str | None = None,
    spice_reader_instance: NetlistSpiceReaderDelegateWithStrings | None = None,
) -> nx.Graph:
    """Convert a Netlist to a networkx graph."""
    G = nx.Graph()
    top_circuits = list(netlist.top_circuits())
    if top_cell:
        matching = [
            circuit
            for circuit in netlist.each_circuit()
            if circuit.name.casefold() == top_cell.casefold()
        ]
        if not matching:
            available = [circuit.name for circuit in netlist.each_circuit()]
            raise ValueError(
                f"{top_cell=!r} not found in the netlist. Available top cells: {available!r}"
            )
        top_circuits = matching[:1]

    all_used_nets: set[str] = set()
    for circuit in top_circuits:
        for device in circuit.each_device():
            device_class = device.device_class()
            parameters = {
                parameter.name: device.parameter(parameter.name)
                for parameter in device_class.parameter_definitions()
            }
            nets = [
                device.net_for_terminal(terminal.name)
                for terminal in device_class.terminal_definitions()
            ]
            device_name = _get_device_name(device)
            G.add_node(device_name, **parameters)
            for net in nets:
                if net is None:
                    continue
                net_name = net.expanded_name()
                G.add_edge(device_name, net_name)
                all_used_nets.add(net_name)
        for subcircuit in circuit.each_subcircuit():
            sub_name = f"{subcircuit.circuit_ref().name}_{subcircuit.expanded_name()}"
            G.add_node(sub_name)
            for pin_id in range(subcircuit.circuit_ref().pin_count()):
                net = subcircuit.net_for_pin(pin_id)
                net_name = net.expanded_name()
                G.add_edge(sub_name, net_name)
                all_used_nets.add(net_name)

    for net_name in all_used_nets:
        G.nodes[net_name]["is_net"] = True

    if not include_labels:
        for node in all_used_nets:
            connections = list(G.neighbors(node))
            G.add_edges_from(itertools.combinations(connections, r=2))
            G.remove_node(node)

    return G


def _logical_spice_lines(text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("*"):
            continue
        if line.startswith("+"):
            if lines:
                lines[-1] += " " + line[1:].strip()
            continue
        lines.append(line)
    return lines


def _graph_from_spice(
    text: str,
    spice_reader: NetlistSpiceReaderDelegate,
    top_cell: str | None = None,
) -> nx.Graph:
    graph = nx.Graph()
    pins: dict[str, list[str]] = {}
    bodies: dict[str, list[tuple[str, ParsedElement]]] = {"": []}
    referenced: set[str] = set()
    current = ""
    for line in _logical_spice_lines(text):
        tokens = line.split()
        name = tokens[0]
        if name.upper() == ".SUBCKT":
            current = tokens[1].casefold()
            pins[current] = list(
                itertools.takewhile(
                    lambda pin: "=" not in pin and pin.upper() != "PARAMS:", tokens[2:]
                )
            )
            bodies[current] = []
        elif name.upper() == ".ENDS":
            current = ""
        elif not name.startswith(".") and len(tokens) >= 3:
            element = name[0].upper()
            parsed = spice_reader.parse_element(line[len(name) :].strip(), element)
            if element == "X":
                referenced.add(parsed.model_name.casefold())
            bodies[current].append((name, parsed))

    def expand(
        cell: str, prefix: str, ports: dict[str, str], stack: tuple[str, ...]
    ) -> None:
        if cell in stack:
            raise ValueError(f"Recursive SPICE subcircuit {cell!r}")
        for name, parsed in bodies[cell]:
            nets = [
                "0" if net == "0" else ports.get(net.casefold(), prefix + net)
                for net in parsed.net_names
            ]
            model = parsed.model_name
            target = model.casefold()
            instance = name[0].upper() == "X"
            if instance and target in pins and not spice_reader.wants_subcircuit(model):
                if len(nets) != len(pins[target]):
                    raise ValueError(f"Wrong pin count for {prefix}{name} ({model})")
                mapping = dict(
                    zip((pin.casefold() for pin in pins[target]), nets, strict=True)
                )
                expand(target, f"{prefix}{name}/", mapping, (*stack, cell))
                continue

            device = prefix + ("x" + name[1:] if instance else name)
            if model:
                device += "_" + model
            while device in graph or device in nets:
                device += "_"
            graph.add_node(
                device, **{k: v for k, v in parsed.parameters.items() if v is not None}
            )
            for net in nets:
                graph.add_node(net, is_net=True)
                graph.add_edge(device, net)

    if top_cell is not None:
        roots = [top_cell.casefold()] if top_cell.casefold() in pins else []
    elif bodies[""]:
        roots = [""]
    else:
        roots = [cell for cell in pins if cell not in referenced]
        if pins and not roots:
            raise ValueError("No top-level SPICE subcircuit")
    for root in roots:
        expand(root, f"{root}/" if len(roots) > 1 else "", {}, ())
    return graph


def networkx_from_spice(
    filepath: PathType,
    include_labels: bool = True,
    top_cell: str | None = None,
    spice_reader: type[NetlistSpiceReaderDelegate]
    | NetlistSpiceReaderDelegate = GdsfactorySpiceReader,
    **kwargs: Any,
) -> nx.Graph:
    """Returns a networkx Graph from a SPICE netlist file or layout netlist file."""
    path = Path(filepath)
    if isinstance(spice_reader, type):
        spice_reader_instance = spice_reader(**kwargs)
    else:
        spice_reader_instance = spice_reader
    match path.suffix:
        case ".l2n" | ".txt" | ".cir" | ".sp" | ".spi" | ".spice":
            G = _graph_from_spice(path.read_text(), spice_reader_instance, top_cell)
        case _:
            logger.warning("Assuming file is SPICE netlist")
            G = _graph_from_spice(path.read_text(), spice_reader_instance, top_cell)
    if not include_labels:
        for node in [node for node in G.nodes if G.nodes[node].get("is_net")]:
            connections = list(G.neighbors(node))
            G.add_edges_from(itertools.combinations(connections, r=2))
            G.remove_node(node)
    return G
