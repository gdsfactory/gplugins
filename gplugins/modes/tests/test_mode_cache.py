"""Tests for the data-only modes cache. No mode solver is run."""

from __future__ import annotations

import pathlib
import pickle

import numpy as np
import pytest

mp = pytest.importorskip("meep")
pytest.importorskip("meep.mpb")

from gplugins.common.utils.get_sparameters_path import get_kwargs_hash  # noqa: E402
from gplugins.modes import find_modes as find_modes_module  # noqa: E402
from gplugins.modes.find_modes import find_modes_waveguide  # noqa: E402
from gplugins.modes.mode_cache import (  # noqa: E402
    is_mode_cached,
    load_mode,
    mode_cache_files,
    save_mode,
)
from gplugins.modes.types import Mode  # noqa: E402


class _Payload:
    """Pickle payload that creates a marker file if it is ever unpickled."""

    def __init__(self, marker: pathlib.Path) -> None:
        self.marker = marker

    def __reduce__(self):
        return (open, (str(self.marker), "w"))


def _make_mode(mode_number: int = 1) -> Mode:
    rng = np.random.default_rng(mode_number)
    shape = (4, 5, 1, 3)
    return Mode(
        mode_number=mode_number,
        wavelength=1.55,
        neff=2.35,
        ng=4.2,
        E=rng.normal(size=shape) + 1j * rng.normal(size=shape),
        H=rng.normal(size=shape) + 1j * rng.normal(size=shape),
        eps=rng.uniform(1, 12, size=(5, 4)),
        y=np.linspace(-1, 1, 4),
        z=np.linspace(-0.5, 0.5, 5),
    )


def test_round_trip(tmp_path: pathlib.Path) -> None:
    mode = _make_mode()
    save_mode(tmp_path, "abc", 0, mode)
    assert is_mode_cached(tmp_path, "abc", 0)

    loaded = load_mode(tmp_path, "abc", 0)
    assert loaded.mode_number == mode.mode_number
    assert loaded.wavelength == mode.wavelength
    assert loaded.neff == mode.neff
    assert loaded.ng == mode.ng
    assert loaded.fraction_te is None
    for name in ("E", "H", "eps", "y", "z"):
        np.testing.assert_array_equal(getattr(loaded, name), getattr(mode, name))
    assert loaded.E.dtype == mode.E.dtype


def test_round_trip_without_arrays(tmp_path: pathlib.Path) -> None:
    mode = Mode(mode_number=2, wavelength=1.31, neff=1.7)
    save_mode(tmp_path, "abc", 1, mode)
    loaded = load_mode(tmp_path, "abc", 1)
    assert loaded.neff == 1.7
    assert loaded.E is None


def test_not_cached_when_a_file_is_missing(tmp_path: pathlib.Path) -> None:
    save_mode(tmp_path, "abc", 0, _make_mode())
    _, filepath_npz = mode_cache_files(tmp_path, "abc", 0)
    filepath_npz.unlink()
    assert not is_mode_cached(tmp_path, "abc", 0)


def test_object_arrays_are_refused(tmp_path: pathlib.Path) -> None:
    mode = Mode(
        mode_number=1,
        wavelength=1.55,
        neff=2.0,
        y=np.array([object(), object()], dtype=object),
    )
    with pytest.raises(ValueError):
        save_mode(tmp_path, "abc", 0, mode)


def test_pickled_npz_is_not_loaded(tmp_path: pathlib.Path) -> None:
    marker = tmp_path / "marker_npz"
    save_mode(tmp_path, "abc", 0, _make_mode())
    _, filepath_npz = mode_cache_files(tmp_path, "abc", 0)
    evil = np.empty(1, dtype=object)
    evil[0] = _Payload(marker)
    np.savez(filepath_npz, y=evil)

    with pytest.raises(ValueError):
        load_mode(tmp_path, "abc", 0)
    assert not marker.exists()


class _FakeModeSolver:
    nmodes = 2

    def __init__(self) -> None:
        self.calls = 0
        self.info = {"sy": 2.0, "sz": 1.0}

    def find_k(self, *args, **kwargs):
        self.calls += 1
        return [2.0, 1.5]

    def get_efield(self, i):
        return np.full((4, 5, 1, 3), i, dtype=complex)

    def get_hfield(self, i):
        return np.full((4, 5, 1, 3), 2 * i, dtype=complex)

    def get_epsilon(self):
        return np.ones((5, 4))


def test_planted_pickle_is_not_loaded(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    solver = _FakeModeSolver()
    monkeypatch.setattr(find_modes_module, "get_mode_solver_rib", lambda **kw: solver)

    kwargs = dict(core_width=0.45)
    h = get_kwargs_hash(
        wavelength=1.55,
        parity=mp.NO_PARITY,
        single_waveguide=True,
        **kwargs,
    )

    # Legacy cache: .pkl (and .json) planted where the old code looked for them.
    marker = tmp_path / "marker_pkl"
    for index in range(solver.nmodes):
        (tmp_path / f"{h}_{index}.pkl").write_bytes(pickle.dumps(_Payload(marker)))
    (tmp_path / f"{h}_1.json").write_text("{}")

    modes = find_modes_waveguide(cache_path=tmp_path, **kwargs)
    assert not marker.exists()
    assert solver.calls == 1
    assert np.isclose(modes[1].neff, 2.0 * 1.55)

    # Second call is served from the new cache without solving again.
    cached = find_modes_waveguide(cache_path=tmp_path, **kwargs)
    assert not marker.exists()
    assert solver.calls == 1
    assert np.isclose(cached[2].neff, 1.5 * 1.55)
    np.testing.assert_array_equal(cached[1].E, modes[1].E)

    # overwrite forces a new solve.
    find_modes_waveguide(cache_path=tmp_path, overwrite=True, **kwargs)
    assert solver.calls == 2
