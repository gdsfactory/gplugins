from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd
import pytest

import gplugins.modes as gm
from gplugins.common.utils.get_sparameters_path import get_kwargs_hash
from gplugins.modes import waveguide
from gplugins.modes.find_modes import find_modes_waveguide
from gplugins.modes.types import Mode

HELPERS = [
    waveguide.find_neff_vs_width_strip,
    waveguide.find_neff_vs_width_rib90,
    waveguide.find_neff_vs_width_nitride,
]


@pytest.fixture
def solver_calls(monkeypatch):
    """Replaces the mode solver of the sweeps, and returns the settings it gets."""
    calls = []

    def find_modes(**kwargs):
        calls.append(kwargs)
        return {
            i: Mode(mode_number=i, wavelength=1.55, neff=3 - 0.1 * i)
            for i in range(1, 5)
        }

    for module, name in [
        ("find_neff_vs_width", "find_modes_waveguide"),
        ("find_coupling_vs_gap", "find_modes_coupler"),
    ]:
        # the package exports functions with the names of these modules
        monkeypatch.setattr(sys.modules[f"gplugins.modes.{module}"], name, find_modes)
    return calls


@pytest.mark.parametrize("find_neff_vs_width", HELPERS)
def test_default_settings_return_the_bundled_results(
    find_neff_vs_width, solver_calls
) -> None:
    df = find_neff_vs_width()
    assert len(df) == 12
    pd.testing.assert_frame_equal(find_neff_vs_width(clad_material=1.44, steps=12), df)
    assert not solver_calls


@pytest.mark.parametrize("find_neff_vs_width", HELPERS)
@pytest.mark.parametrize(
    "settings",
    [
        dict(clad_material=1.0),
        dict(box_material=1.0),
        dict(core_thickness=0.3),
        dict(slab_thickness=0.05),
        dict(sidewall_angle=10.0),
        dict(resolution=20),
        dict(wavelength=1.31),
        dict(width1=0.4),
    ],
)
def test_other_settings_run_the_solver(
    find_neff_vs_width, settings, solver_calls
) -> None:
    bundled = find_neff_vs_width()
    assert not solver_calls
    df = find_neff_vs_width(**settings)
    assert len(df) == len(solver_calls) == 12
    assert list(df) == list(bundled)
    if "width1" in settings:
        assert df.width[0] == settings["width1"]
    else:
        assert solver_calls[0].items() >= settings.items()


def test_labels_do_not_depend_on_the_file(solver_calls, tmp_path) -> None:
    filepath = tmp_path / "neff.csv"
    computed = gm.find_neff_vs_width(steps=2, filepath=filepath)
    read = gm.find_neff_vs_width(steps=2, filepath=filepath)
    assert len(solver_calls) == 2
    assert list(computed) == ["1", "2", "3", "4", "width"]
    pd.testing.assert_frame_equal(computed, read)


def test_other_settings_keep_the_bundled_results(solver_calls) -> None:
    before = waveguide.find_neff_vs_width_strip()
    waveguide.find_neff_vs_width_strip(clad_material=1.0, overwrite=True)
    pd.testing.assert_frame_equal(waveguide.find_neff_vs_width_strip(), before)


def test_filepath_replaces_the_bundled_results(solver_calls, tmp_path) -> None:
    filepath = tmp_path / "neff.csv"
    waveguide.find_neff_vs_width_strip(filepath=filepath)
    assert len(solver_calls) == 12
    assert filepath.exists()


@pytest.mark.parametrize("find_neff_vs_width", HELPERS)
def test_bundled_results_match_the_solver(find_neff_vs_width) -> None:
    bundled = find_neff_vs_width().iloc[[0, -1]].reset_index(drop=True)
    df = find_neff_vs_width(steps=2, cache_path=None)
    np.testing.assert_allclose(df["width"], bundled["width"])
    np.testing.assert_allclose(df["1"], bundled["1"], atol=1e-3)


@pytest.mark.parametrize("sweep", [gm.find_neff_vs_width, gm.find_coupling_vs_gap])
@pytest.mark.parametrize("overwrite", [False, True])
def test_overwrite_reaches_the_solver(sweep, overwrite, solver_calls) -> None:
    sweep(steps=2, overwrite=overwrite)
    assert [call["overwrite"] for call in solver_calls] == [overwrite] * 2


def test_modes_cached_by_an_earlier_version_are_not_used(tmp_path) -> None:
    settings = dict(core_width=0.5, resolution=10, nmodes=2)
    neff = find_modes_waveguide(cache_path=tmp_path, **settings)[1].neff

    # Store wrong modes under the key without a version.
    old = get_kwargs_hash(wavelength=1.55, parity=0, single_waveguide=True, **settings)
    for path in list(tmp_path.iterdir()):
        _, index = path.stem.split("_")
        renamed = path.rename(tmp_path / f"{old}_{index}{path.suffix}")
        if path.suffix == ".json":
            renamed.write_text(
                json.dumps(json.loads(renamed.read_text()) | {"neff": 1})
            )

    for _ in range(2):  # solves again, then reads the new cache
        modes = find_modes_waveguide(cache_path=tmp_path, **settings)
        assert np.isclose(modes[1].neff, neff)
