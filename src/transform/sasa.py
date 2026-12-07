"""Solvent accessible surface area by the Shrake-Rupley method.

Method (documented in docs/business_rules.md, BR3):
  * every heavy atom is a sphere of its Bondi van der Waals radius plus a
    1.4 A water probe;
  * SPHERE_POINTS test points are spread evenly on that sphere (golden spiral);
  * a point is buried if it lies strictly inside the expanded sphere of any
    other atom; the atom's area is 4*pi*(r+probe)^2 times its exposed fraction.

The occlusion test is vectorised: atoms are grouped by expanded radius (only a
handful of distinct values), and a KD-tree per group counts, for every test
point at once, the atoms of that group closer than their own expanded radius.
An atom's own test points lie exactly on its expanded sphere, so querying with
radius r - EPS excludes the atom itself without any bookkeeping.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np
from scipy.spatial import cKDTree

from src import config

EPS = 1e-6


def sphere_points(n: int = config.SPHERE_POINTS) -> np.ndarray:
    """n near-uniform unit vectors (golden-section spiral)."""
    i = np.arange(n) + 0.5
    phi = np.arccos(1.0 - 2.0 * i / n)
    theta = np.pi * (1.0 + 5 ** 0.5) * i
    return np.column_stack([np.cos(theta) * np.sin(phi), np.sin(theta) * np.sin(phi), np.cos(phi)])


def atom_radii(elements: Sequence[str]) -> np.ndarray:
    return np.array([config.VDW_RADII.get(e.upper(), config.DEFAULT_VDW) for e in elements], dtype=float)


def shrake_rupley(xyz: np.ndarray, elements: Sequence[str], probe: float = config.PROBE_RADIUS,
                  n_points: int = config.SPHERE_POINTS) -> np.ndarray:
    """Per-atom SASA in A^2."""
    xyz = np.asarray(xyz, dtype=float).reshape(-1, 3)
    n = len(xyz)
    if n == 0:
        return np.zeros(0)
    expanded = atom_radii(elements) + probe
    unit = sphere_points(n_points)
    points = (xyz[:, None, :] + expanded[:, None, None] * unit[None, :, :]).reshape(-1, 3)
    buried = np.zeros(len(points), dtype=bool)
    for r in np.unique(expanded):
        members = xyz[expanded == r]
        counts = cKDTree(members).query_ball_point(points, r - EPS, return_length=True)
        buried |= counts > 0
    exposed_fraction = 1.0 - buried.reshape(n, n_points).mean(axis=1)
    return 4.0 * np.pi * expanded ** 2 * exposed_fraction
