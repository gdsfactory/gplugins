"""Tests for group-delay (time-of-flight) helpers."""

from __future__ import annotations

import numpy as np
import pytest

from gplugins.common.utils.group_delay import (
    check_group_delay,
    group_delay_from_phase,
    group_delay_from_sparameter,
    group_delay_from_sparameters,
)

C_M_S = 299_792_458.0


def _linear_phase(tau_fs: float = 100.0) -> tuple[np.ndarray, np.ndarray]:
    wavelength_um = np.linspace(1.5, 1.6, 101)
    omega = 2 * np.pi * C_M_S / (wavelength_um * 1e-6)
    return wavelength_um, -omega * tau_fs * 1e-15


def test_group_delay_from_phase_recovers_constant_delay() -> None:
    wavelength_um, phase_rad = _linear_phase()
    tau = group_delay_from_phase(wavelength_um, phase_rad)
    np.testing.assert_allclose(tau, 100.0, atol=1e-6)


def test_group_delay_from_phase_descending_wavelength() -> None:
    wavelength_um, phase_rad = _linear_phase()
    tau = group_delay_from_phase(wavelength_um[::-1], phase_rad[::-1])
    np.testing.assert_allclose(tau, 100.0, atol=1e-6)


def test_group_delay_from_sparameter_recovers_constant_delay() -> None:
    wavelength_um, phase_rad = _linear_phase()
    tau = group_delay_from_sparameter(wavelength_um, np.exp(1j * phase_rad))
    np.testing.assert_allclose(tau, 100.0, atol=1e-6)


def test_group_delay_from_sparameters_dict() -> None:
    wavelength_um, phase_rad = _linear_phase()
    sp = {
        "wavelengths": wavelength_um,
        "o1@0,o2@0": np.exp(1j * phase_rad),
        "o1@0,o1@0": np.exp(1j * phase_rad * 2),
    }
    delays = group_delay_from_sparameters(sp)
    np.testing.assert_allclose(delays["wavelengths"], wavelength_um)
    np.testing.assert_allclose(delays["o1@0,o2@0"], 100.0, atol=1e-6)
    np.testing.assert_allclose(delays["o1@0,o1@0"], 200.0, atol=1e-6)
    selected = group_delay_from_sparameters(sp, keys=["o1@0,o2@0"])
    assert list(selected) == ["wavelengths", "o1@0,o2@0"]


def test_group_delay_from_sparameters_rejects_missing_keys() -> None:
    with pytest.raises(ValueError, match="wavelengths"):
        group_delay_from_sparameters({"o1@0,o2@0": [1.0 + 0j, 1.0 + 0j]})
    wavelength_um, phase_rad = _linear_phase()
    sp = {"wavelengths": wavelength_um, "o1@0,o2@0": np.exp(1j * phase_rad)}
    with pytest.raises(ValueError, match="o1@0,o3@0"):
        group_delay_from_sparameters(sp, keys=["o1@0,o3@0"])


def test_check_group_delay_flat_trace_passes_at_zero_tolerance() -> None:
    result = check_group_delay(np.full(3, 87.9), 0.0)
    assert result.passed
    assert result.rms_deviation_fs == 0.0
    assert result.mean_fs == pytest.approx(87.9)
    assert result.spread_fs == 0.0


def test_check_group_delay_varying_trace_fails() -> None:
    result = check_group_delay(np.array([0.0, 10.0, 20.0]), 1.0)
    assert not result.passed
    assert result.mean_fs == pytest.approx(10.0)
    assert result.spread_fs == pytest.approx(18.0)


def test_group_delay_from_phase_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="finite"):
        group_delay_from_phase([1.54, 1.55, np.inf], [0.0, 1.0, 2.0])
    with pytest.raises(ValueError, match="finite"):
        group_delay_from_phase([1.54, 1.55], [0.0, np.nan])
    with pytest.raises(ValueError, match="monotonic"):
        group_delay_from_phase([1.55, 1.55], [0.0, 1.0])
    with pytest.raises(ValueError, match="positive"):
        group_delay_from_phase([-1.55, 1.55], [0.0, 1.0])
    with pytest.raises(ValueError, match="same shape"):
        group_delay_from_phase([1.54, 1.55, 1.56], [0.0, 1.0])
    with pytest.raises(ValueError, match="1-D"):
        group_delay_from_phase([[1.54, 1.55]], [[0.0, 1.0]])


def test_group_delay_from_sparameter_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="zeros"):
        group_delay_from_sparameter([1.54, 1.55], [1.0 + 0j, 0j])
    with pytest.raises(ValueError, match="finite"):
        group_delay_from_sparameter([1.54, 1.55], [1.0 + 0j, np.inf + 0j])
    with pytest.raises(ValueError, match="same shape"):
        group_delay_from_sparameter([1.54, 1.55, 1.56], [1.0 + 0j, 1.0 + 0j])


def test_check_group_delay_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="tolerance_fs"):
        check_group_delay([1.0, 2.0], -1.0)
    with pytest.raises(ValueError, match="finite"):
        check_group_delay([1.0, np.inf], 1.0)
