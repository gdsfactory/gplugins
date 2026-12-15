from __future__ import annotations

from typing import ClassVar

import numpy as np
import pytest

from gplugins.tidy3d import modes

RADII = (5.0, 10.0, 20.0)


class FakeWaveguide:
    """Waveguide stand-in whose bend/straight overlap is given by a lookup."""

    overlaps: ClassVar[dict[float, np.ndarray]] = {}

    def __init__(self, num_modes: int = 1, bend_radius: float | None = None, **kwargs):
        """Store the mode count and bend radius."""
        self.num_modes = num_modes
        self.bend_radius = bend_radius
        self.kwargs = kwargs

    def __iter__(self):
        """Yield the fields `dict(waveguide)` reads."""
        yield "num_modes", self.num_modes
        yield "bend_radius", self.bend_radius

    def overlap(self, other: FakeWaveguide) -> np.ndarray:
        return self.overlaps[self.bend_radius]


def _old_formula(overlaps, num_modes, track, modes_to_track) -> np.ndarray:
    """Return the value computed before the double square was made explicit."""
    results = []
    for overlap in overlaps:
        if track:
            results.append([np.max(np.abs(overlap[:, m]) ** 2) for m in modes_to_track])
        else:
            results.append(np.diagonal(overlap) ** 2 if num_modes > 1 else overlap**2)
    return np.abs(results) ** 2


def _complex_matrix(rng: np.random.Generator, size: int) -> np.ndarray:
    magnitude = rng.uniform(0.5, 1.0, (size, size))
    phase = rng.uniform(-np.pi, np.pi, (size, size))
    return magnitude * np.exp(1j * phase)


def _sweep(overlaps, num_modes: int, **kwargs) -> np.ndarray:
    FakeWaveguide.overlaps = dict(zip(RADII, overlaps))
    waveguide = FakeWaveguide(num_modes=num_modes, bend_radius=RADII[0])
    return modes.sweep_bend_mismatch(waveguide, RADII, **kwargs)


@pytest.fixture(autouse=True)
def fake_waveguide(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(modes, "Waveguide", FakeWaveguide)


def test_bend_mismatch_single_mode() -> None:
    rng = np.random.default_rng(0)
    overlaps = [_complex_matrix(rng, 1).reshape(()) for _ in RADII]

    result = _sweep(overlaps, num_modes=1)

    expected = np.array([np.abs(t) ** 4 for t in overlaps])
    assert result.shape == (len(RADII),)
    np.testing.assert_allclose(result, expected)
    np.testing.assert_allclose(result, _old_formula(overlaps, 1, False, (0,)))


def test_bend_mismatch_two_modes_diagonal() -> None:
    rng = np.random.default_rng(1)
    overlaps = [_complex_matrix(rng, 2) for _ in RADII]

    result = _sweep(overlaps, num_modes=2)

    expected = np.array([np.abs(np.diagonal(t)) ** 4 for t in overlaps])
    assert result.shape == (len(RADII), 2)
    np.testing.assert_allclose(result, expected)
    np.testing.assert_allclose(result, _old_formula(overlaps, 2, False, (0,)))


@pytest.mark.parametrize("modes_to_track", [(0,), (0, 1)])
def test_bend_mismatch_tracked(modes_to_track) -> None:
    rng = np.random.default_rng(2)
    overlaps = [_complex_matrix(rng, 2) for _ in RADII]

    result = _sweep(
        overlaps, num_modes=2, track_modes=True, modes_to_track=modes_to_track
    )

    expected = np.array(
        [[np.max(np.abs(t[:, m])) ** 4 for m in modes_to_track] for t in overlaps]
    )
    assert result.shape == (len(RADII), len(modes_to_track))
    np.testing.assert_allclose(result, expected)
    np.testing.assert_allclose(result, _old_formula(overlaps, 2, True, modes_to_track))
