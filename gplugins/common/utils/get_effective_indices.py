"""Calculate effective index for a 1D mode."""

from __future__ import annotations

from typing import Literal

import numpy as np
from scipy.optimize import brentq


def get_effective_indices(
    core_material: float,
    nsubstrate: float,
    clad_materialding: float,
    thickness: float,
    wavelength: float,
    polarization: Literal["te", "tm"],
) -> list[float]:
    """Returns the effective refractive indices of all guided modes, lowest first.

    Args:
        core_material: Refractive index of the core material.
        nsubstrate: Refractive index of the substrate.
        clad_materialding: Refractive index of the cladding.
        thickness: Thickness of the film in um.
        wavelength: Wavelength in um.
        polarization: Either "te" or "tm".

    .. code::

        -----------------      |
        clad_materialding             inf
        -----------------      |
        core_material              thickness
        -----------------      |
        nsubstrate            inf
        -----------------      |

    .. code::

        import gplugins as sim

        neffs = sim.get_effective_indices(
            core_material=3.4777,
            clad_materialding=1.444,
            nsubstrate=1.444,
            thickness=0.22,
            wavelength=1.55,
            polarization="te",
        )

    """
    if polarization not in ("te", "tm"):
        raise ValueError('Polarization must be "te" or "tm"')

    k_0 = 2 * np.pi / wavelength
    n_low = max(nsubstrate, clad_materialding)
    if n_low >= core_material:
        return []

    tm = polarization == "tm"
    r_s = (core_material / nsubstrate) ** 2 if tm else 1
    r_c = (core_material / clad_materialding) ** 2 if tm else 1

    def phase(neff: float) -> float:
        """Phase across the film. It is m * pi for mode m, and falls steadily with neff."""
        k_f = k_0 * np.sqrt(max(core_material**2 - neff**2, 0))
        k_s = k_0 * np.sqrt(max(neff**2 - nsubstrate**2, 0))
        k_c = k_0 * np.sqrt(max(neff**2 - clad_materialding**2, 0))
        return k_f * thickness - np.arctan2(r_s * k_s, k_f) - np.arctan2(r_c * k_c, k_f)

    def mode_equation(neff: float, m: int) -> float:
        return phase(neff) - m * np.pi

    # each guided mode has exactly one root between n_low and core_material
    number_of_modes = max(int(np.ceil(phase(n_low) / np.pi)), 0)
    return sorted(
        float(brentq(mode_equation, n_low, core_material, args=(m,), xtol=1e-13))
        for m in range(number_of_modes)
    )


def test_effective_index() -> None:
    neff = get_effective_indices(
        core_material=3.4777,
        clad_materialding=1.444,
        nsubstrate=1.444,
        thickness=0.22,
        wavelength=1.55,
        polarization="te",
    )
    assert np.isclose(neff[0], 2.8494636999424405)


if __name__ == "__main__":
    print(
        get_effective_indices(
            core_material=3.4777,
            clad_materialding=1.444,
            nsubstrate=1.444,
            thickness=0.22,
            wavelength=1.55,
            polarization="te",
        )
    )
