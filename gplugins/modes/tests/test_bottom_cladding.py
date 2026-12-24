from __future__ import annotations

import meep as mp
import numpy as np
import pytest
from scipy.optimize import brentq

from gplugins.modes.find_modes import find_modes_coupler, find_modes_waveguide
from gplugins.modes.get_mode_solver_coupler import get_mode_solver_coupler
from gplugins.modes.get_mode_solver_rib import get_mode_solver_rib

n_si, n_sio2 = 3.47, 1.44
RESOLUTION = 50


def get_index(mode_solver, y: float, z: float) -> float:
    """Returns the refractive index of the pixel at (y, z)."""
    eps = np.asarray(mode_solver.get_epsilon())
    iy, iz = (
        int((position / size + 0.5) * n)
        for position, size, n in zip(
            (y, z), (mode_solver.info["sy"], mode_solver.info["sz"]), eps.shape
        )
    )
    return eps[iy, iz] ** 0.5


def get_solver(coupler: bool, **kwargs):
    """Returns a mode solver, the y of a core, and the z of the core bottom."""
    kwargs = dict(core_thickness=0.4, resolution=RESOLUTION) | kwargs
    if coupler:
        solver = get_mode_solver_coupler(core_width=0.5, gap=0.5, ymargin=1.0, **kwargs)
        y, zmin = 0.5, 0.0
    else:
        solver = get_mode_solver_rib(core_width=0.5, sy=3.0, **kwargs)
        y, zmin = 0.0, -0.2
    solver.init_params(p=mp.NO_PARITY, reset_fields=False)
    return solver, y, zmin


@pytest.mark.parametrize("sidewall_angle", [None, 10.0])
@pytest.mark.parametrize("coupler", [False, True])
def test_slab_and_core_share_their_bottom(coupler, sidewall_angle) -> None:
    key = "sidewall_angles" if coupler else "sidewall_angle"
    solver, y, zmin = get_solver(coupler, slab_thickness=0.1, **{key: sidewall_angle})

    for z, index_core, index_slab in [
        (-0.05, n_sio2, n_sio2),
        (0.05, n_si, n_si),
        (0.15, n_si, n_sio2),
        (0.35, n_si, n_sio2),
        (0.45, n_sio2, n_sio2),
    ]:
        assert np.isclose(get_index(solver, y, zmin + z), index_core), z
        assert np.isclose(get_index(solver, 1.2, zmin + z), index_slab), z


@pytest.mark.parametrize("coupler", [False, True])
def test_box_material(coupler) -> None:
    solver, y, zmin = get_solver(coupler, clad_material=1.0, box_material=n_sio2)
    assert np.isclose(get_index(solver, y, zmin + 0.2), n_si)
    assert np.isclose(get_index(solver, y, zmin + 0.5), 1.0)
    assert np.isclose(get_index(solver, 1.2, zmin + 0.05), 1.0)
    for z in (zmin - 0.05, -0.95):
        assert np.isclose(get_index(solver, y, z), n_sio2)
        assert np.isclose(get_index(solver, 1.2, z), n_sio2)


@pytest.mark.parametrize("coupler", [False, True])
def test_box_thickness(coupler) -> None:
    solver, y, zmin = get_solver(
        coupler, clad_material=1.0, box_material=n_sio2, box_thickness=0.3
    )
    assert np.isclose(get_index(solver, y, zmin - 0.25), n_sio2)
    assert np.isclose(get_index(solver, y, zmin - 0.35), 1.0)


@pytest.mark.parametrize("coupler", [False, True])
def test_box_thicker_than_the_cell_stays_below_the_core(coupler) -> None:
    kwargs = dict(clad_material=1.0, box_material=n_sio2)
    solver, _, _ = get_solver(coupler, **kwargs)
    thick, _, _ = get_solver(coupler, box_thickness=5.0, **kwargs)
    np.testing.assert_allclose(thick.get_epsilon(), solver.get_epsilon())


@pytest.mark.parametrize("solver", [get_mode_solver_rib, get_mode_solver_coupler])
def test_wrong_box_raises(solver) -> None:
    with pytest.raises(ValueError, match="needs a box_material"):
        solver(box_thickness=1.0)
    with pytest.raises(ValueError, match="must be positive"):
        solver(box_material=n_sio2, box_thickness=0.0)


def test_no_space_for_the_box_raises() -> None:
    with pytest.raises(ValueError, match="Increase sz"):
        get_mode_solver_rib(box_material=n_sio2, core_thickness=2.0, sz=2.0)


def test_strip_has_no_slab() -> None:
    """Every row of pixels through the core of a strip is the same."""
    solver = get_mode_solver_rib(core_width=0.45, slab_thickness=0.0, resolution=20)
    solver.init_params(p=mp.NO_PARITY, reset_fields=False)
    eps = np.asarray(solver.get_epsilon())
    middle = eps.shape[1] // 2
    np.testing.assert_allclose(eps[:, middle], eps[:, middle + 1])


@pytest.mark.parametrize("clad_material, box_material", [(1.0, n_sio2), (n_sio2, 1.0)])
def test_neff_matches_asymmetric_slab(clad_material, box_material) -> None:
    """A core wider than the cell is a slab, whose TE0 mode has an exact solution."""
    thickness, wavelength = 0.22, 1.55
    k0 = 2 * np.pi / wavelength

    def dispersion(neff: float) -> float:
        kappa = k0 * np.sqrt(n_si**2 - neff**2)
        gammas = (k0 * np.sqrt(neff**2 - n**2) for n in (1.0, n_sio2))
        return kappa * thickness - sum(np.arctan(gamma / kappa) for gamma in gammas)

    neff = brentq(dispersion, n_sio2 + 1e-9, n_si - 1e-9)

    modes = find_modes_waveguide(
        core_width=1.0,
        sy=0.1,
        sz=3.0,
        core_thickness=thickness,
        clad_material=clad_material,
        box_material=box_material,
        nmodes=1,
        resolution=100,
        wavelength=wavelength,
        cache_path=None,
    )
    assert np.isclose(modes[1].neff, neff, atol=2e-3), (modes[1].neff, neff)


@pytest.mark.parametrize("find_modes", [find_modes_waveguide, find_modes_coupler])
def test_neff_with_box_is_between_air_and_oxide(find_modes) -> None:
    kwargs = dict(core_width=0.5, resolution=20, nmodes=1, cache_path=None)
    air = find_modes(clad_material=1.0, **kwargs)[1].neff
    air_on_oxide = find_modes(clad_material=1.0, box_material=n_sio2, **kwargs)[1].neff
    oxide = find_modes(clad_material=n_sio2, **kwargs)[1].neff
    assert air < air_on_oxide < oxide
