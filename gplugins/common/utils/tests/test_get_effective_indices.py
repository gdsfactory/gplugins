"""Checks get_effective_indices against the textbook symmetric slab."""

import numpy as np
import pytest

from gplugins.common.utils.get_effective_indices import get_effective_indices

N_CORE = 3.4777
N_CLAD = 1.444
WAVELENGTH = 1.55


@pytest.mark.parametrize("thickness", [0.1, 0.15, 0.22, 0.3])
@pytest.mark.parametrize("polarization", ["te", "tm"])
def test_fundamental_mode(polarization: str, thickness: float) -> None:
    """The lowest mode solves kx tan(kx h / 2) = r gamma, with r = 1 (TE) or (n_core / n_clad)**2 (TM)."""
    neffs = get_effective_indices(
        core_material=N_CORE,
        nsubstrate=N_CLAD,
        clad_materialding=N_CLAD,
        thickness=thickness,
        wavelength=WAVELENGTH,
        polarization=polarization,
    )
    assert neffs, f"no {polarization} mode found"
    neff = max(neffs)

    k0 = 2 * np.pi / WAVELENGTH
    kx = k0 * np.sqrt(N_CORE**2 - neff**2)
    gamma = k0 * np.sqrt(neff**2 - N_CLAD**2)
    r = (N_CORE / N_CLAD) ** 2 if polarization == "tm" else 1
    np.testing.assert_allclose(kx * np.tan(kx * thickness / 2), r * gamma, rtol=1e-6)


def test_tm_220nm_silicon() -> None:
    neffs = get_effective_indices(
        core_material=N_CORE,
        nsubstrate=N_CLAD,
        clad_materialding=N_CLAD,
        thickness=0.22,
        wavelength=WAVELENGTH,
        polarization="tm",
    )
    np.testing.assert_allclose(neffs, [2.0546], atol=1e-4)


@pytest.mark.parametrize("thickness", [0.1, 0.22, 0.3, 0.6, 1.0, 2.0])
@pytest.mark.parametrize("polarization", ["te", "tm"])
def test_number_of_modes(polarization: str, thickness: float) -> None:
    """A symmetric slab guides ceil(V / pi) modes, with V = k0 h sqrt(n_core**2 - n_clad**2)."""
    neffs = get_effective_indices(
        core_material=N_CORE,
        nsubstrate=N_CLAD,
        clad_materialding=N_CLAD,
        thickness=thickness,
        wavelength=WAVELENGTH,
        polarization=polarization,
    )
    v = 2 * np.pi / WAVELENGTH * thickness * np.sqrt(N_CORE**2 - N_CLAD**2)
    assert len(neffs) == np.ceil(v / np.pi)
    assert np.all(np.diff(neffs) > 0)
