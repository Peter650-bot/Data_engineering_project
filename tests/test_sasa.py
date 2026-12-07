"""The exposure calculation (BR3) against cases with a known answer."""
import numpy as np
import pandas as pd
import pytest

from src import config
from src.transform.integrate import exposure_class, relative_exposure
from src.transform.sasa import shrake_rupley, sphere_points


def test_sphere_points_are_unit_vectors_and_balanced():
    p = sphere_points(200)
    assert p.shape == (200, 3)
    assert np.allclose(np.linalg.norm(p, axis=1), 1.0)
    assert np.allclose(p.mean(axis=0), 0.0, atol=0.02)   # evenly spread


def test_isolated_atom_has_full_sphere_area():
    area = shrake_rupley(np.zeros((1, 3)), ["C"])
    r = config.VDW_RADII["C"] + config.PROBE_RADIUS
    assert area[0] == pytest.approx(4 * np.pi * r ** 2)


def test_distant_atoms_do_not_occlude_each_other():
    xyz = np.array([[0, 0, 0], [50, 0, 0]], dtype=float)
    a = shrake_rupley(xyz, ["N", "O"])
    for value, el in zip(a, ["N", "O"]):
        assert value == pytest.approx(4 * np.pi * (config.VDW_RADII[el] + config.PROBE_RADIUS) ** 2)


def test_touching_atoms_lose_area_symmetrically():
    xyz = np.array([[0, 0, 0], [3.0, 0, 0]], dtype=float)
    a = shrake_rupley(xyz, ["C", "C"])
    full = 4 * np.pi * (config.VDW_RADII["C"] + config.PROBE_RADIUS) ** 2
    # equal up to sampling noise (the spiral points are not mirror-symmetric)
    assert a[0] < full and a[0] == pytest.approx(a[1], rel=0.05)
    # analytic cap: the fraction of a sphere of radius R cut by a plane at d/2 is (1 - d/(2R)) / 2
    R = config.VDW_RADII["C"] + config.PROBE_RADIUS
    expected = full * (1 - (1 - 3.0 / (2 * R)) / 2)
    assert a.mean() == pytest.approx(expected, rel=0.03)


def test_atom_buried_in_a_shell_has_no_area():
    shell = 2.0 * sphere_points(60)          # a dense shell of atoms around the centre
    xyz = np.vstack([[0, 0, 0], shell])
    a = shrake_rupley(xyz, ["C"] * len(xyz))
    assert a[0] == pytest.approx(0.0)


def test_relative_exposure_uses_tien_maximum_and_classes():
    rel = relative_exposure(pd.Series([129.0, 10.0]), pd.Series(["ALA", "GLY"]))
    assert rel.tolist() == pytest.approx([1.0, 10.0 / 104.0])
    assert exposure_class(rel).tolist() == ["exposed", "buried"]
    assert pd.isna(relative_exposure(pd.Series([50.0]), pd.Series(["UNK"]))[0])
