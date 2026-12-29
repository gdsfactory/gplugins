"""Checks silicon_diffused_gaussian_profile against cases with a known answer."""

import numpy as np
import pytest

from gplugins.process.diffusion import D, silicon_diffused_gaussian_profile
from gplugins.process.implant_tables import silicon_gaussian_profile

DOSE = 1e12  # ions/cm2
z = np.linspace(-2, 3, 5001)  # um, wide enough to hold the whole profile


@pytest.mark.parametrize("dopant", ["boron", "phosphorus", "arsenic"])
def test_no_anneal_matches_implant(dopant: str) -> None:
    implant = silicon_gaussian_profile(dopant, dose=DOSE, E=100, z=z)
    diffused = silicon_diffused_gaussian_profile(
        dopant, dose=DOSE, E=100, t=0, T=1000, z=z
    )
    np.testing.assert_allclose(diffused, implant, rtol=1e-9)


@pytest.mark.parametrize("t", [0, 600, 3600])
def test_dose_is_conserved(t: float) -> None:
    """The full Gaussian keeps the dose. z starts above the surface (z < 0) for this reason."""
    diffused = silicon_diffused_gaussian_profile(
        "phosphorus", dose=DOSE, E=100, t=t, T=1000, z=z
    )
    dose = np.trapezoid(diffused, z * 1e-4)  # um to cm
    np.testing.assert_allclose(dose, DOSE, rtol=1e-6)


def test_dose_below_the_surface() -> None:
    """In an infinite medium, part of the dose spreads to z < 0 and is missing from the silicon."""
    diffused = silicon_diffused_gaussian_profile(
        "phosphorus", dose=DOSE, E=100, t=3600, T=1000
    )
    dose = np.trapezoid(diffused, np.linspace(0, 1, 1000) * 1e-4)  # um to cm
    np.testing.assert_allclose(dose / DOSE, 0.875, atol=1e-3)


def test_variance_grows_by_2Dt() -> None:
    def variance(t: float) -> float:
        c = silicon_diffused_gaussian_profile(
            "phosphorus", dose=DOSE, E=100, t=t, T=1000, z=z
        )
        mean = np.average(z, weights=c)
        return np.average((z - mean) ** 2, weights=c)

    t = 600
    expected = 2 * D("phosphorus", T=1000) * 1e8 * t  # cm2 to um2
    np.testing.assert_allclose(variance(t) - variance(0), expected, rtol=1e-6)
