"""Data-only disk cache for modes.

Each mode is stored as two files that share a prefix:

- ``<prefix>.json``: the scalar fields of the Mode.
- ``<prefix>.npz``: the arrays (E, H, eps, y, z), written with ``np.savez``.

Files are read back with ``np.load(..., allow_pickle=False)``, so a cache
file can never execute code. Legacy ``.pkl`` files are never read.
"""

from __future__ import annotations

import json
import pathlib

import numpy as np

from gplugins.modes.types import Mode

ARRAY_FIELDS = ("E", "H", "eps", "y", "z")
SCALAR_FIELDS = tuple(f for f in Mode.model_fields if f not in ARRAY_FIELDS)


def mode_cache_files(
    cache_path: str | pathlib.Path, key: str, index: int
) -> tuple[pathlib.Path, pathlib.Path]:
    """Returns the (json, npz) file paths for one mode of a cache entry."""
    cache_path = pathlib.Path(cache_path)
    return cache_path / f"{key}_{index}.json", cache_path / f"{key}_{index}.npz"


def is_mode_cached(cache_path: str | pathlib.Path, key: str, index: int) -> bool:
    """Returns True if both files of a cached mode exist."""
    return all(p.exists() for p in mode_cache_files(cache_path, key, index))


def save_mode(cache_path: str | pathlib.Path, key: str, index: int, mode: Mode) -> None:
    """Writes a mode to the cache: scalars as json, arrays as npz (no pickle)."""
    filepath_json, filepath_npz = mode_cache_files(cache_path, key, index)

    arrays = {}
    for name in ARRAY_FIELDS:
        value = getattr(mode, name)
        if value is None:
            continue
        array = np.asarray(value)
        if array.dtype.hasobject:
            raise ValueError(
                f"Mode field {name!r} has dtype {array.dtype}, "
                "only numeric arrays can be cached"
            )
        arrays[name] = array

    np.savez(filepath_npz, **arrays)
    filepath_json.write_text(
        mode.model_dump_json(include=set(SCALAR_FIELDS)), encoding="utf-8"
    )


def load_mode(cache_path: str | pathlib.Path, key: str, index: int) -> Mode:
    """Rebuilds a mode from the cache without unpickling anything."""
    filepath_json, filepath_npz = mode_cache_files(cache_path, key, index)

    scalars = json.loads(filepath_json.read_text(encoding="utf-8"))
    scalars = {k: v for k, v in scalars.items() if k in SCALAR_FIELDS}

    with np.load(filepath_npz, allow_pickle=False) as data:
        arrays = {name: data[name] for name in ARRAY_FIELDS if name in data.files}

    return Mode(**scalars, **arrays)
