from __future__ import annotations

import meep as mp


def get_bottom_cladding(
    material: float,
    zmax: float,
    sz: float,
    thickness: float | None = None,
) -> mp.Block:
    """Returns the bottom cladding (box) of a waveguide for an MPB simulation.

    Args:
        material: bottom cladding refractive index.
        zmax: top of the bottom cladding, where the waveguide core starts (um).
        sz: simulation region height (um), centered at z=0.
        thickness: bottom cladding thickness (um).
            Defaults to all the space down to the edge of the simulation region.

    """
    space = zmax + sz / 2
    if space <= 0:
        raise ValueError(
            f"No space for the bottom cladding below z={zmax} in a simulation region "
            f"with sz={sz}. Increase sz."
        )
    if thickness is None:
        thickness = space
    elif thickness <= 0:
        raise ValueError(f"box_thickness={thickness} must be positive.")

    # The simulation region is periodic, so a thicker block would come back in
    # through the top and replace part of the top cladding.
    thickness = min(thickness, space)
    return mp.Block(
        size=mp.Vector3(mp.inf, mp.inf, thickness),
        material=mp.Medium(index=material),
        center=mp.Vector3(z=zmax - thickness / 2),
    )
