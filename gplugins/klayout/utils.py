"""Helpers for loading layouts with gdsfactory."""

from __future__ import annotations

import gdsfactory as gf
from gdsfactory.typings import ComponentOrPath


def component_or_path_to_component(gdspath: ComponentOrPath) -> gf.Component:
    """Return a gdsfactory Component for a GDS path or component."""
    if isinstance(gdspath, gf.Component):
        return gdspath
    return gf.import_gds(gdspath)
