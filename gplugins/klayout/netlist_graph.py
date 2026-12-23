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
    G = nx.Graph()
    nets_used: set[str] = set()
    current_circuit: str | None = None
    for line in _logical_spice_lines(text):
        upper = line.upper()
        if upper.startswith(".SUBCKT"):
            tokens = line.split()
            current_circuit = tokens[1] if len(tokens) > 1 else None
            continue
        if upper.startswith(".ENDS"):
            current_circuit = None
            continue
        if line.startswith("."):
            continue
        if (
            top_cell is not None
            and current_circuit is not None
            and current_circuit.casefold() != top_cell.casefold()
        ):
            continue
        tokens = line.split()
        if len(tokens) < 3:
            continue
        element = tokens[0][0].upper()
        parsed = spice_reader.parse_element(line[len(tokens[0]) :].strip(), element)
        if not parsed.net_names:
            continue
        instance_name = tokens[0][1:]
        model_name = parsed.model_name
        if element == "X":
            node_name = (
                f"x{instance_name}_{model_name}" if model_name else f"x{instance_name}"
            )
        else:
            node_name = (
                f"{element}{instance_name}_{model_name}"
                if model_name
                else f"{element}{instance_name}"
            )
        while node_name in G:
            node_name += "_"
        G.add_node(node_name)
        for net in parsed.net_names:
            G.add_edge(node_name, net)
            nets_used.add(net)
        for key, value in parsed.parameters.items():
            if value is not None:
                G.nodes[node_name][key] = value
    for net in nets_used:
        G.nodes[net]["is_net"] = True
    return G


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
