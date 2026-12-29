from __future__ import annotations

import inspect
import pathlib
from functools import partial

import pandas as pd

from gplugins.modes.find_modes import find_modes_waveguide
from gplugins.modes.find_neff_vs_width import find_neff_vs_width
from gplugins.modes.get_mode_solver_rib import get_mode_solver_rib

PATH = pathlib.Path(__file__).parent.absolute() / "modes"

nm = 1e-3
core_thickness_silicon = 220 * nm
core_thickness_nitride = 400 * nm


def _find_neff_vs_width(
    bundled: pathlib.Path, settings: dict, /, *args, **kwargs
) -> pd.DataFrame:
    """Sweep waveguide width, or read the bundled results if they apply.

    Args:
        bundled: CSV file with the results for the settings.
        settings: arguments of find_neff_vs_width that the results were made with.
        args: positional arguments of find_neff_vs_width.
        kwargs: arguments of find_neff_vs_width, instead of those in settings.
            If any changes the results, the bundled file is neither read nor written.
    """
    kwargs = (
        inspect.signature(find_neff_vs_width).bind_partial(*args).arguments | kwargs
    )
    defaults = {
        name: parameter.default
        for function in (get_mode_solver_rib, find_modes_waveguide, find_neff_vs_width)
        for name, parameter in inspect.signature(function).parameters.items()
        if parameter.default is not parameter.empty
    } | settings
    same_results = all(
        name in defaults and value == defaults[name]
        for name, value in kwargs.items()
        if name not in ("cache_path", "filepath", "overwrite")
    )
    if same_results:
        kwargs.setdefault("filepath", bundled)
    return find_neff_vs_width(**(settings | kwargs))


find_neff_vs_width_strip = partial(
    _find_neff_vs_width,
    PATH / "neff_vs_width_strip.csv",
    dict(core_thickness=core_thickness_silicon, slab_thickness=0),
)
find_neff_vs_width_rib90 = partial(
    _find_neff_vs_width,
    PATH / "neff_vs_width_rib.csv",
    dict(core_thickness=core_thickness_silicon, slab_thickness=90 * nm),
)

find_neff_vs_width_nitride = partial(
    _find_neff_vs_width,
    PATH / "neff_vs_width_nitride.csv",
    dict(
        core_thickness=core_thickness_nitride,
        slab_thickness=0.0,
        core_material=2.0,
        width1=200 * nm,
        width2=1500 * nm,
    ),
)


if __name__ == "__main__":
    import matplotlib.pyplot as plt

    import gplugins.modes as gm

    df = find_neff_vs_width_strip()
    df = find_neff_vs_width_rib90()
    df = find_neff_vs_width_nitride()
    gm.plot_neff_vs_width(df)
    plt.show()
