from __future__ import annotations

import inspect
import itertools
import json
import shutil
from collections.abc import Mapping, Sequence
from math import inf
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import gdsfactory as gf
import gmsh
import numpy as np
from gdsfactory.gpdk import LAYER_STACK
from gdsfactory.technology import LayerStack
from gdsfactory.typings import Ports
from meshwell.cad import cad
from meshwell.mesh import mesh
from pandas import read_csv

from gplugins.common.base_models.simulation import ElectrostaticResults
from gplugins.common.types import RFMaterialSpec
from gplugins.common.utils.async_helpers import (
    execute_and_stream_output,
    run_async_with_event_loop,
)
from gplugins.common.utils.get_component_with_net_layers import (
    compare_layerlevel_and_port_layers,
    get_component_with_net_layers,
)
from gplugins.meshwell.get_meshwell_3D import get_meshwell_prisms

ELECTROSTATIC_JSON = "electrostatic.json"
ELECTROSTATIC_TEMPLATE = Path(__file__).parent / ELECTROSTATIC_JSON


def _deep_update(base: Mapping[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    """Recursively merge ``updates`` into a copy of ``base``."""
    result = dict(base)
    for key, value in updates.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _deep_update(result[key], value)
        else:
            result[key] = value
    return result


def _terminal_surfaces(
    surfaces: Sequence[str],
    port_names: Sequence[str],
    conductors: set[str],
    dielectrics: set[str],
) -> tuple[list[list[str]], list[str], bool]:
    """Group conductor interfaces that survive removal of the metal volumes."""
    signals: dict[str, list[str]] = {name: [] for name in port_names}
    ground: list[str] = []
    for surface in surfaces:
        sides = set(surface.split("___"))
        metals = {side for side in sides if side.partition("@")[0] in conductors}
        if len(metals) > 1:
            raise ValueError(f"Conductors touch at {surface!r}")
        if not metals or not sides.intersection(dielectrics):
            continue
        _, delimiter, terminal = metals.pop().partition("@")
        if not delimiter:
            ground.append(surface)
        elif terminal in signals:
            signals[terminal].append(surface)
        else:
            raise ValueError(f"Unknown terminal on {surface!r}")

    for name, faces in signals.items():
        if not faces:
            raise ValueError(f"Terminal {name!r} has no dielectric interface")
    floating = not ground
    if len(signals) <= int(floating):
        raise ValueError("Palace needs at least two conductors including the reference")
    groups = list(signals.values())
    if floating:
        # A floating Maxwell matrix has a constant-potential null mode.
        ground = groups.pop()
    return groups, ground, floating


def _generate_json(
    simulation_folder: Path,
    name: str,
    signals: Sequence[Sequence[str]],
    bodies: dict[str, str],
    ground: Sequence[str],
    material_spec: RFMaterialSpec,
    physical_name_to_dimtag_map: dict[str, tuple[int, int]],
    solver_config: Mapping[str, Any] | None = None,
) -> None:
    """Write the Palace electrostatic problem for the active dielectric volumes."""
    with open(ELECTROSTATIC_TEMPLATE) as fp:
        palace_json_data = json.load(fp)

    attributes: dict[str, list[int]] = {}
    for body, material in bodies.items():
        attributes.setdefault(material, []).append(physical_name_to_dimtag_map[body][1])

    palace_json_data["Model"]["Mesh"] = f"{name}.msh"
    palace_json_data["Domains"]["Materials"] = [
        {
            "Attributes": tags,
            "Permittivity": material_spec[material]["relative_permittivity"],
        }
        for material, tags in attributes.items()
    ]
    palace_json_data["Boundaries"]["Ground"] = {
        "Attributes": [physical_name_to_dimtag_map[layer][1] for layer in ground]
    }

    palace_json_data["Boundaries"]["Terminal"] = [
        {
            "Index": i,
            "Attributes": [
                physical_name_to_dimtag_map[signal][1] for signal in signal_group
            ],
        }
        for i, signal_group in enumerate(signals, 1)
    ]

    if solver_config is not None:
        palace_json_data["Solver"] = _deep_update(
            palace_json_data["Solver"], solver_config
        )
    palace_json_data["Solver"]["Electrostatic"]["Save"] = len(signals)

    with open(simulation_folder / f"{name}.json", "w", encoding="utf-8") as fp:
        json.dump(palace_json_data, fp, indent=4)


def _palace(simulation_folder: Path, name: str, n_processes: int = 1) -> None:
    """Run simulations with Palace."""
    palace = shutil.which("palace")
    if palace is None:
        raise RuntimeError("palace not found. Make sure it is available in your PATH.")
    json_file = Path(name).with_suffix(".json")
    command = [palace]
    if n_processes != 1:
        command.extend(["-np", str(n_processes)])
    command.append(str(json_file))
    process = run_async_with_event_loop(
        execute_and_stream_output(
            command,
            shell=False,
            log_file_dir=simulation_folder,
            log_file_str=json_file.stem + "_palace",
            cwd=simulation_folder,
        )
    )
    if process.returncode:
        log = simulation_folder / f"{json_file.stem}_palace_err.log"
        raise RuntimeError(f"Palace exited with code {process.returncode}. See {log}")


def _read_palace_results(
    simulation_folder: Path,
    mesh_filename: str,
    ports: Ports,
    is_temporary: bool,
    floating: bool = False,
) -> ElectrostaticResults:
    """Fetch results from successful Palace simulations."""
    # terminal-C.csv holds the Maxwell coefficients; terminal-Cm.csv is the lumped matrix.
    csv_file = simulation_folder / "postpro" / "terminal-C.csv"
    raw_capacitance_matrix = read_csv(csv_file, dtype=float).values[
        :, 1:
    ]  # remove index

    n = len(ports) - int(floating)
    if (
        raw_capacitance_matrix.shape != (n, n)
        or not np.isfinite(raw_capacitance_matrix).all()
    ):
        raise ValueError(f"Expected a finite {n} by {n} Maxwell matrix in {csv_file}")
    if floating:
        # Charge conservation and potential-shift invariance fix the reference row and column.
        matrix = np.empty((n + 1, n + 1))
        matrix[:n, :n] = raw_capacitance_matrix
        matrix[n, :n] = -raw_capacitance_matrix.sum(axis=0)
        matrix[:n, n] = -raw_capacitance_matrix.sum(axis=1)
        matrix[n, n] = raw_capacitance_matrix.sum()
        raw_capacitance_matrix = matrix

    return ElectrostaticResults(
        capacitance_matrix={
            (port_i.name, port_j.name): raw_capacitance_matrix[i][j]
            for (i, port_i), (j, port_j) in itertools.product(
                enumerate(ports), enumerate(ports)
            )
        },
        **(
            {}
            if is_temporary
            else dict(
                mesh_location=simulation_folder / mesh_filename,
                field_file_location=simulation_folder
                / "postpro"
                / "paraview"
                / "electrostatic"
                / "electrostatic.pvd",
            )
        ),
    )


def run_capacitive_simulation_palace(
    component: gf.Component,
    n_processes: int = 1,
    layer_stack: LayerStack | None = None,
    material_spec: RFMaterialSpec | None = None,
    simulation_folder: Path | str | None = None,
    solver_config: Mapping[str, Any] | None = None,
    mesh_parameters: dict[str, Any] | None = None,
    mesh_file: Path | str | None = None,
) -> ElectrostaticResults:
    """Run electrostatic finite element method simulations using
    `Palace`_.
    Returns the field solution and resulting capacitance matrix.

    Unported conductors are grounded. If all conductors have ports, the last
    port is the reference for the field solves. The returned Maxwell matrix
    includes all ports, with zero row and column sums for this floating case.

    .. note:: You should have `palace` in your PATH.

    Args:
        component: Simulation environment as a gdsfactory component.
        n_processes: Number of processes to use for parallelization
        layer_stack:
            :class:`~LayerStack` defining defining what layers to include in the simulation
            and the material properties and thicknesses.
        material_spec:
            :class:`~RFMaterialSpec` defining material parameters for the ones used in ``layer_stack``.
        simulation_folder:
            Directory for storing the simulation results.
            Default is a temporary directory.
        solver_config: Palace-specific parameters. This will be expanded to ``config["Solver"]`` in
            the Palace config, see `Palace documentation <https://awslabs.github.io/palace/stable/config/reference/>`_
        mesh_parameters:
            Keyword arguments to provide to :func:`~meshwell.mesh.mesh`.
        mesh_file: Path to a ready mesh to use. Useful for reusing one mesh file.
            By default a mesh is generated according to ``mesh_parameters``.

    .. _Palace: https://github.com/awslabs/palace
    """
    if not isinstance(n_processes, int):
        raise TypeError(f"n_processes must be an integer, got {type(n_processes)}")
    if n_processes < 1:
        raise ValueError(f"n_processes must be >= 1, got {n_processes}")

    if solver_config:
        order = solver_config.get("Order")
        if order is not None:
            if not isinstance(order, int):
                raise TypeError(f"Solver Order must be an integer, got {type(order)}")
            if order < 1:
                raise ValueError(f"Solver Order must be >= 1, got {order}")

    if layer_stack is None:
        layer_stack = LayerStack(
            layers={
                k: LAYER_STACK.layers[k]
                for k in (
                    "core",
                    "substrate",
                    "box",
                )
            }
        )
    if material_spec is None:
        material_spec: RFMaterialSpec = {
            "si": {"relative_permittivity": 11.45},
            "sio2": {"relative_permittivity": 1},
            "vacuum": {"relative_permittivity": 1},
        }

    temp_dir = TemporaryDirectory()
    simulation_folder = Path(simulation_folder or temp_dir.name)
    simulation_folder.mkdir(exist_ok=True, parents=True)

    layer_stack = LayerStack(layers=dict(layer_stack.layers))
    boundary_delimiter = "boundary"
    filename = component.name + ".msh"
    if mesh_file:
        shutil.copyfile(str(mesh_file), str(simulation_folder / filename))
    else:
        # Generate a version of the component where layers are split according to ports they touch
        if component.ports:
            mesh_component = component.dup()
            mesh_component.flatten()
            component = get_component_with_net_layers(
                component=mesh_component,
                layer_stack=layer_stack,
                port_names=[p.name for p in component.ports],
                delimiter="@",
            )
        filename = component.name + ".msh"

        prisms = get_meshwell_prisms(
            component=component,
            layer_stack=layer_stack,
        )
        cad(
            entities_list=prisms,
            output_file=(
                cad_output := (simulation_folder / filename).with_suffix(".xao")
            ),
            boundary_delimiter=boundary_delimiter,
            progress_bars=True,
        )
        mesh(
            input_file=cad_output,
            output_file=(simulation_folder / filename).with_suffix(".msh"),
            boundary_delimiter=boundary_delimiter,
            dim=3,
            **(mesh_parameters or {}),
        )

    # Re-read the mesh
    # `interruptible` works on gmsh versions >= 4.11.2
    gmsh.initialize(
        **(
            {"interruptible": False}
            if "interruptible" in inspect.getfullargspec(gmsh.initialize).args
            else {}
        )
    )
    try:
        gmsh.merge(str(simulation_folder / filename))
        tags = {
            gmsh.model.getPhysicalName(*dimtag): dimtag
            for dimtag in gmsh.model.getPhysicalGroups()
        }
        # Palace reads Gmsh 2.2 meshes through MFEM.
        gmsh.option.setNumber("Mesh.MshFileVersion", 2.2)
        gmsh.write(str(simulation_folder / filename))
    finally:
        gmsh.finalize()

    materials = {k: v.material for k, v in layer_stack.layers.items() if "@" not in k}
    if background := (mesh_parameters or {}).get("background_tag", "vacuum"):
        materials[background] = background
    conductors = {
        key
        for key, level in layer_stack.layers.items()
        if "@" not in key
        and (
            any(
                compare_layerlevel_and_port_layers(level, port)
                for port in component.ports
            )
            or material_spec.get(level.material, {}).get("relative_permittivity") == inf
        )
    }
    bodies = {
        key: material
        for key, material in materials.items()
        if key in tags and tags[key][0] == 3 and key not in conductors
    }
    signals, ground, floating = _terminal_surfaces(
        [key for key, (dim, _) in tags.items() if dim == 2],
        [port.name for port in component.ports],
        conductors,
        set(bodies),
    )
    _generate_json(
        simulation_folder,
        component.name,
        signals,
        bodies,
        ground,
        material_spec,
        tags,
        solver_config,
    )
    _palace(simulation_folder, filename, n_processes)

    results = _read_palace_results(
        simulation_folder,
        filename,
        component.ports,
        is_temporary=str(simulation_folder) == temp_dir.name,
        floating=floating,
    )
    temp_dir.cleanup()
    return results


if __name__ == "__main__":
    import json
    from pathlib import Path

    c = gf.components.interdigital_capacitor()
    with TemporaryDirectory() as tmp_dir:
        r = run_capacitive_simulation_palace(c, simulation_folder=tmp_dir)
        # Print capacitance matrix
        print("\n📈 CAPACITANCE MATRIX:")
        for key, value in r.capacitance_matrix.items():
            print(f"   C[{key[0]},{key[1]}] = {value:.2e} F")
