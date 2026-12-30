"""Group-delay (time-of-flight) helpers for S-parameter spectra.

S-parameter magnitude alone does not say how long light takes to
traverse a component, nor how that delay varies with wavelength. Two
paths with the same drawn length can arrive at different times, and a
device whose phase slope walks with wavelength distorts pulses even
when its magnitude response is flat.

This module derives that timing from a simulated or measured phase
spectrum, ``tau = -d(phi) / d(omega)``. It is solver-independent
(numpy only) and works on the S-parameter dictionaries the simulation
plugins already produce: a ``"wavelengths"`` array in um plus one
complex array per port pair, for example ``"o1@0,o2@0"``.

Nothing here validates a design for fabrication; the helpers only
post-process spectra that a simulation or measurement already produced.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

__all__ = [
    "GroupDelayCheck",
    "check_group_delay",
    "group_delay_from_phase",
    "group_delay_from_sparameter",
    "group_delay_from_sparameters",
]

_C_M_S = 299_792_458.0
"""Speed of light in vacuum (m/s)."""


@dataclass(frozen=True)
class GroupDelayCheck:
    """Result of :func:`check_group_delay`.

    Attributes:
        passed: Whether the RMS delay deviation is within tolerance.
        mean_fs: Mean group delay over the band (fs).
        rms_deviation_fs: RMS deviation from the mean delay (fs).
        spread_fs: p95 minus p5 group delay over the band (fs).
        tolerance_fs: Tolerance the RMS deviation was checked against (fs).
    """

    passed: bool
    mean_fs: float
    rms_deviation_fs: float
    spread_fs: float
    tolerance_fs: float


def _as_finite_1d(values: npt.ArrayLike, name: str) -> npt.NDArray[np.float64]:
    """Return ``values`` as a finite 1-D float64 array or raise."""
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1 or array.size < 2:
        msg = f"{name} must be 1-D with at least two points"
        raise ValueError(msg)
    if not np.all(np.isfinite(array)):
        msg = f"{name} must contain only finite values"
        raise ValueError(msg)
    return array


def _check_wavelength(wavelength_um: npt.NDArray[np.float64]) -> None:
    """Validate positive, strictly monotonic wavelengths."""
    if np.any(wavelength_um <= 0):
        msg = "wavelength_um must contain only positive values"
        raise ValueError(msg)
    steps = np.diff(wavelength_um)
    if not (np.all(steps > 0) or np.all(steps < 0)):
        msg = "wavelength_um must be strictly monotonic"
        raise ValueError(msg)


def group_delay_from_phase(
    wavelength_um: npt.ArrayLike,
    phase_rad: npt.ArrayLike,
) -> npt.NDArray[np.float64]:
    """Compute group delay from an unwrapped phase spectrum.

    Args:
        wavelength_um: Wavelengths in um, strictly monotonic.
        phase_rad: Unwrapped phase in radians at each wavelength
            (transmission or reflection; the sign convention is the
            caller's, ``tau`` follows ``-d(phi) / d(omega)``).

    Returns:
        Group delay in fs at each wavelength, in the input order.

    Raises:
        ValueError: If the inputs are not finite 1-D arrays of the same
            shape with at least two points, or the wavelengths are not
            positive and strictly monotonic.
    """
    wavelength = _as_finite_1d(wavelength_um, "wavelength_um")
    phase = _as_finite_1d(phase_rad, "phase_rad")
    if wavelength.shape != phase.shape:
        msg = "wavelength_um and phase_rad must have the same shape"
        raise ValueError(msg)
    _check_wavelength(wavelength)
    omega = 2 * np.pi * _C_M_S / (wavelength * 1e-6)
    order = np.argsort(omega)
    tau_sorted = -np.gradient(phase[order], omega[order]) * 1e15
    tau = np.empty_like(tau_sorted)
    tau[order] = tau_sorted
    return tau


def group_delay_from_sparameter(
    wavelength_um: npt.ArrayLike,
    sparameter: npt.ArrayLike,
) -> npt.NDArray[np.float64]:
    """Compute group delay from a complex S-parameter spectrum.

    The phase is unwrapped along the input order before
    differentiating, so the wavelength sweep must be sampled finely
    enough that the true phase step between neighbouring points stays
    below pi radians.

    Args:
        wavelength_um: Wavelengths in um, strictly monotonic.
        sparameter: Complex S-parameter at each wavelength.

    Returns:
        Group delay in fs at each wavelength, in the input order.

    Raises:
        ValueError: If the inputs are not finite 1-D arrays of the same
            shape with at least two points, the wavelengths are not
            positive and strictly monotonic, or an S-parameter is zero
            (its phase is undefined).
    """
    wavelength = _as_finite_1d(wavelength_um, "wavelength_um")
    values = np.asarray(sparameter, dtype=np.complex128)
    if values.ndim != 1 or values.size < 2:
        msg = "sparameter must be 1-D with at least two points"
        raise ValueError(msg)
    if wavelength.shape != values.shape:
        msg = "wavelength_um and sparameter must have the same shape"
        raise ValueError(msg)
    if not np.all(np.isfinite(values)):
        msg = "sparameter must contain only finite values"
        raise ValueError(msg)
    if np.any(values == 0):
        msg = "sparameter must not contain zeros (phase is undefined)"
        raise ValueError(msg)
    phase = np.unwrap(np.angle(values))
    return group_delay_from_phase(wavelength, phase)


def group_delay_from_sparameters(
    sp: Mapping[str, Any],
    keys: Sequence[str] | None = None,
    wavelength_key: str = "wavelengths",
) -> dict[str, npt.NDArray[np.float64]]:
    """Compute group delay for every port pair in an S-parameter dict.

    Args:
        sp: S-parameter dictionary as produced by the simulation
            plugins: ``sp[wavelength_key]`` holds wavelengths in um
            and every other key (for example ``"o1@0,o2@0"``) holds a
            complex S-parameter array.
        keys: Port-pair keys to process. Defaults to every key other
            than ``wavelength_key``.
        wavelength_key: Key holding the wavelength array, in um.

    Returns:
        Dictionary with the wavelength array under ``wavelength_key``
        and the group delay in fs under each processed port-pair key,
        in the input wavelength order.

    Raises:
        ValueError: If ``wavelength_key`` or a requested key is
            missing, or any spectrum fails validation in
            :func:`group_delay_from_sparameter`.
    """
    if wavelength_key not in sp:
        msg = f"Did not find {wavelength_key!r} in {list(sp.keys())}"
        raise ValueError(msg)
    wavelength = _as_finite_1d(sp[wavelength_key], "wavelength_um")
    _check_wavelength(wavelength)
    selected = (
        tuple(key for key in sp if key != wavelength_key)
        if keys is None
        else tuple(keys)
    )
    delays: dict[str, npt.NDArray[np.float64]] = {
        wavelength_key: wavelength,
    }
    for key in selected:
        if key not in sp:
            msg = f"Did not find {key!r} in {list(sp.keys())}"
            raise ValueError(msg)
        delays[key] = group_delay_from_sparameter(wavelength, sp[key])
    return delays


def check_group_delay(
    group_delay_fs: npt.ArrayLike,
    tolerance_fs: float,
) -> GroupDelayCheck:
    """Check that group-delay variation over a band stays in tolerance.

    A flat delay only shifts a pulse in time; variation across the
    band distorts it. The check therefore bounds the RMS deviation
    from the mean delay (and reports the p95-p5 spread), not the mean
    itself.

    Args:
        group_delay_fs: Group delay samples over the band, in fs.
        tolerance_fs: Maximum allowed RMS deviation, in fs.

    Returns:
        A :class:`GroupDelayCheck` with the verdict and statistics.

    Raises:
        ValueError: If the samples are not a finite 1-D array with at
            least two points, or the tolerance is negative or
            non-finite.
    """
    tau = _as_finite_1d(group_delay_fs, "group_delay_fs")
    if not np.isfinite(tolerance_fs) or tolerance_fs < 0:
        msg = "tolerance_fs must be non-negative and finite"
        raise ValueError(msg)
    # Center on the first sample so a perfectly flat trace has an RMS
    # deviation of exactly zero instead of a rounding-level residue.
    centered = tau - tau[0]
    mean = float(tau[0] + np.mean(centered))
    rms = float(np.sqrt(np.mean((centered - np.mean(centered)) ** 2)))
    spread = float(np.percentile(tau, 95) - np.percentile(tau, 5))
    return GroupDelayCheck(
        passed=bool(rms <= tolerance_fs),
        mean_fs=mean,
        rms_deviation_fs=rms,
        spread_fs=spread,
        tolerance_fs=float(tolerance_fs),
    )
