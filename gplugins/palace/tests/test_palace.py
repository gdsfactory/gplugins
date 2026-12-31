import shutil
from math import inf
from pathlib import Path

import gdsfactory as gf
import numpy as np
import pytest
from gdsfactory.component import Component
from gdsfactory.components.analog.interdigital_capacitor import (
    interdigital_capacitor,
)
from gdsfactory.gpdk import LAYER
from gdsfactory.technology import LayerStack
from gdsfactory.technology.layer_stack import LayerLevel
from meshwell.resolution import ConstantInField, ThresholdField

from gplugins.palace import (
    run_capacitive_simulation_palace,
    run_scattering_simulation_palace,
)
from gplugins.palace.get_capacitance import (
    _palace,
    _read_palace_results,
    _terminal_surfaces,
)

layer_stack = LayerStack(
    layers=dict(
        substrate=LayerLevel(
            name="substrate",
            layer=LAYER.WAFER,
            thickness=500,
            zmin=0,
            material="Si",
            mesh_order=99,
        ),
        bw=LayerLevel(
            name="bw",
            layer=LAYER.WG,
            thickness=200e-3,
            zmin=500,
            material="Nb",
            mesh_order=2,
        ),
    )
)
material_spec = {
    "Si": {"relative_permittivity": 11.45, "relative_permeability": 1},
    "Nb": {"relative_permittivity": inf, "relative_permeability": 1},
    "vacuum": {"relative_permittivity": 1, "relative_permeability": 1},
}


@pytest.fixture
@gf.cell
def geometry() -> Component:
    c = gf.Component()
    cap = c << interdigital_capacitor(layer=LAYER.WG)
    # Add ports for marking capacitor terminals
    for port in cap.ports:
        c.add_port(name=f"bw_{port.name}", port=port)
    # Add simulation area layer around the layout
    (xmin, ymin), (xmax, ymax) = c.bbox
    c.add_rectangle(LAYER.WAFER, xmin - 50, ymin - 50, xmax + 50, ymax + 50)
    return c


def get_reasonable_mesh_parameters_capacitance(c: Component):
    return dict(
        # background_tag="vacuum",
        # background_padding=(0,) * 5 + (700,),
        # port_names=[port.name for port in c.ports],
        default_characteristic_length=50,
        resolution_specs={
            "bw": [ConstantInField(resolution=100, apply_to="surfaces")],
            "substrate": [
                ConstantInField(resolution=200, apply_to="curves"),
                ConstantInField(resolution=150, apply_to="surfaces"),
                ConstantInField(resolution=300, apply_to="volumes"),
            ],
            "vacuum": [ConstantInField(resolution=200, apply_to="surfaces")],
            **{
                f"bw@{port.name}___substrate": [
                    ThresholdField(
                        sizemin=20,
                        distmin=4,
                        distmax=30,
                        sizemax=100,
                        apply_to="curves",
                    )
                ]
                # Older style:
                # {  # `__` is used as the layer to port delimiter for Palace
                #     "resolution": 10,
                #     "DistMax": 30,
                #     "DistMin": 10,
                #     "SizeMax": 10,
                #     "SizeMin": 1,
                # }
                for port in c.ports
            },
        },
    )


def test_read_palace_results_reads_maxwell_capacitance_matrix(tmp_path: Path) -> None:
    postpro = tmp_path / "postpro"
    postpro.mkdir()
    # The two files disagree so reading the lumped one instead of the Maxwell one fails.
    (postpro / "terminal-Cm.csv").write_text(
        ",0,1\n0,90.0,-80.0\n1,-70.0,60.0\n", encoding="utf-8"
    )
    (postpro / "terminal-C.csv").write_text(
        ",0,1\n0,5.0,-2.0\n1,-3.0,4.0\n", encoding="utf-8"
    )
    ports = [
        gf.Port(name=name, orientation=0, center=(0, 0), width=1, layer=LAYER.WG)
        for name in ("o1", "o2")
    ]

    results = _read_palace_results(tmp_path, "geometry.msh", ports, is_temporary=True)

    assert results.capacitance_matrix == {
        ("o1", "o1"): 5.0,
        ("o1", "o2"): -2.0,
        ("o2", "o1"): -3.0,
        ("o2", "o2"): 4.0,
    }
    assert results.mesh_location is None
    assert results.field_file_location is None


def test_reference_uses_only_dielectric_interfaces() -> None:
    surfaces = [
        "bw@p1___substrate",
        "substrate___bw@p10",
        "bw@p1___boundary",
        "bw@p10___boundary",
        "substrate___boundary",
    ]
    args = (["p1", "p10"], {"bw"}, {"substrate"})
    assert _terminal_surfaces(surfaces, *args) == ([[surfaces[0]]], [surfaces[1]], True)
    assert _terminal_surfaces([*surfaces, "bw___substrate"], *args) == (
        [[surfaces[0]], [surfaces[1]]],
        ["bw___substrate"],
        False,
    )
    with pytest.raises(ValueError, match="p1.*no dielectric"):
        _terminal_surfaces(surfaces[1:], *args)
    with pytest.raises(ValueError, match="Conductors touch"):
        _terminal_surfaces([*surfaces, "bw@p1___bw@p10"], *args)


def test_floating_maxwell_matrix(tmp_path: Path) -> None:
    postpro = tmp_path / "postpro"
    postpro.mkdir()
    csv = postpro / "terminal-C.csv"
    csv.write_text(",1,2\n1,5,-2\n2,-2,4\n")
    ports = [
        gf.Port(name=name, orientation=0, center=(0, 0), width=1, layer=LAYER.WG)
        for name in ("p1", "p2", "ref")
    ]
    result = _read_palace_results(tmp_path, "mesh.msh", ports, True, floating=True)
    np.testing.assert_array_equal(
        result.raw_capacitance_matrix, [[5, -2, -3], [-2, 4, -2], [-3, -2, 5]]
    )
    with pytest.raises(ValueError, match="finite 3 by 3"):
        _read_palace_results(tmp_path, "mesh.msh", ports, True)


def test_palace_failure_reports_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = shutil.which("false")
    if executable is None:
        pytest.skip("No false executable")
    monkeypatch.setattr(
        "gplugins.palace.get_capacitance.shutil.which", lambda _: executable
    )
    with pytest.raises(RuntimeError, match="Palace exited with code 1"):
        _palace(tmp_path, "geometry.msh")


def test_grounded_capacitor(geometry: Component, tmp_path: Path) -> None:
    component = geometry.dup()
    component.add_rectangle(LAYER.WG, -30, -10, -20, 35)
    result = run_capacitive_simulation_palace(
        component,
        layer_stack=layer_stack,
        material_spec=material_spec,
        mesh_parameters=get_reasonable_mesh_parameters_capacitance(component),
        simulation_folder=tmp_path,
    )
    matrix = result.raw_capacitance_matrix
    assert matrix.shape == (2, 2)
    assert np.all(matrix.sum(axis=1) > 0)
    assert matrix[0, 1] < 0
    np.testing.assert_allclose(matrix, matrix.T, atol=0, rtol=1e-5)


def test_palace_capacitance_simulation_runs(geometry, tmp_path) -> None:
    results = run_capacitive_simulation_palace(
        geometry,
        layer_stack=layer_stack,
        material_spec=material_spec,
        mesh_parameters=get_reasonable_mesh_parameters_capacitance(geometry),
        simulation_folder=tmp_path,
    )
    matrix = results.raw_capacitance_matrix
    assert matrix.shape == (2, 2)
    assert matrix[0, 0] > 0
    np.testing.assert_allclose(matrix, matrix[0, 0] * np.array([[1, -1], [-1, 1]]))
    assert set(layer_stack.layers.keys()) == {"bw", "substrate"}
    assert results.mesh_location
    assert results.field_file_location


@pytest.mark.parametrize("n_processes", [(1), (2), (4)])
def test_palace_capacitance_simulation_n_processes(geometry, n_processes) -> None:
    run_capacitive_simulation_palace(
        geometry,
        layer_stack=layer_stack,
        material_spec=material_spec,
        n_processes=n_processes,
        mesh_parameters=get_reasonable_mesh_parameters_capacitance(geometry),
    )


@pytest.mark.parametrize("invalid_n_processes", [0, -1, -5, 1.5, "two", None])
def test_palace_capacitance_simulation_invalid_n_processes(
    geometry, invalid_n_processes
) -> None:
    with pytest.raises((ValueError, TypeError)):
        run_capacitive_simulation_palace(
            geometry,
            layer_stack=layer_stack,
            material_spec=material_spec,
            mesh_parameters=get_reasonable_mesh_parameters_capacitance(geometry),
            n_processes=invalid_n_processes,
        )


@pytest.mark.parametrize("element_order", [(1), (2), (3)])
def test_palace_capacitance_simulation_element_order(geometry, element_order) -> None:
    run_capacitive_simulation_palace(
        geometry,
        layer_stack=layer_stack,
        material_spec=material_spec,
        solver_config={"Order": element_order},
        mesh_parameters=get_reasonable_mesh_parameters_capacitance(geometry),
    )


@pytest.mark.parametrize("invalid_element_order", [0, -1, 1.5, "two"])
def test_palace_capacitance_simulation_invalid_element_order(
    geometry, invalid_element_order
) -> None:
    with pytest.raises((ValueError, TypeError)):
        run_capacitive_simulation_palace(
            geometry,
            layer_stack=layer_stack,
            material_spec=material_spec,
            solver_config={"Order": invalid_element_order},
            mesh_parameters=get_reasonable_mesh_parameters_capacitance(geometry),
        )


@pytest.mark.skip(reason="TODO")
def test_palace_capacitance_simulation_mesh_size_field(geometry) -> None:
    pass


@pytest.mark.skip(reason="TODO")
def test_palace_capacitance_simulation_flip_chip(geometry) -> None:
    pass


@pytest.mark.skip(reason="TODO")
def test_palace_capacitance_simulation_pyvista_plot(geometry) -> None:
    pass


@pytest.mark.skip(reason="TODO")
def test_palace_capacitance_simulation_cdict_form(geometry) -> None:
    pass


def get_reasonable_mesh_parameters_scattering(c: Component):
    return dict(
        # background_tag="vacuum",
        # background_padding=(0,) * 5 + (700,),
        port_names=c.ports,
        default_characteristic_length=200,
        resolutions={
            "bw": {
                "resolution": 15,
            },
            "substrate": {
                "resolution": 40,
            },
            "vacuum": {
                "resolution": 40,
            },
            **{
                f"bw{port}": {
                    "resolution": 20,
                    "DistMax": 30,
                    "DistMin": 10,
                    "SizeMax": 14,
                    "SizeMin": 3,
                }
                for port in c.ports
            },
        },
    )


@pytest.mark.skip(reason="Palace not in CI")
@pytest.mark.parametrize("geometry", [True], indirect=True)
def test_palace_scattering_simulation_runs(geometry) -> None:
    c = geometry
    run_scattering_simulation_palace(
        c,
        layer_stack=layer_stack,
        material_spec=material_spec,
        mesh_parameters=get_reasonable_mesh_parameters_scattering(c),
    )


@pytest.mark.skip(reason="TODO")
@pytest.mark.parametrize(
    "geometry, n_processes", [(True, 1), (True, 2), (True, 4)], indirect=["geometry"]
)
def test_palace_scattering_simulation_n_processes(geometry, n_processes) -> None:
    c = geometry
    run_scattering_simulation_palace(
        c,
        layer_stack=layer_stack,
        material_spec=material_spec,
        n_processes=n_processes,
        mesh_parameters=get_reasonable_mesh_parameters_scattering(c),
    )


@pytest.mark.skip(reason="TODO")
@pytest.mark.parametrize(
    "geometry, element_order", [(True, 1), (True, 2), (True, 3)], indirect=["geometry"]
)
def test_palace_scattering_simulation_element_order(geometry, element_order) -> None:
    c = geometry()
    run_scattering_simulation_palace(
        c,
        layer_stack=layer_stack,
        material_spec=material_spec,
        solver_config={"Order": element_order},
        mesh_parameters=get_reasonable_mesh_parameters_scattering(c),
    )


@pytest.mark.skip(reason="TODO")
def test_palace_scattering_simulation_mesh_size_field(geometry) -> None:
    pass


@pytest.mark.skip(reason="TODO")
def test_palace_scattering_simulation_flip_chip(geometry) -> None:
    pass


@pytest.mark.skip(reason="TODO")
def test_palace_scattering_simulation_pyvista_plot(geometry) -> None:
    pass
