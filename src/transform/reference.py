"""Static reference data for dim_residue_type (a seed table, not an extracted source).

Classes follow standard biochemistry textbooks (side chain at pH 7):
  polarity  nonpolar | polar | positive | negative
  size      tiny | small | medium | large (side-chain volume class)
Hydropathy: Kyte & Doolittle (1982).
"""
import pandas as pd

from src import config

# code3: (code1, name, polarity, charge, size_class, aromatic, kd_hydropathy)
RESIDUE_TYPES = {
    "ALA": ("A", "Alanine", "nonpolar", 0, "tiny", False, 1.8),
    "ARG": ("R", "Arginine", "positive", 1, "large", False, -4.5),
    "ASN": ("N", "Asparagine", "polar", 0, "small", False, -3.5),
    "ASP": ("D", "Aspartate", "negative", -1, "small", False, -3.5),
    "CYS": ("C", "Cysteine", "polar", 0, "tiny", False, 2.5),
    "GLN": ("Q", "Glutamine", "polar", 0, "medium", False, -3.5),
    "GLU": ("E", "Glutamate", "negative", -1, "medium", False, -3.5),
    "GLY": ("G", "Glycine", "nonpolar", 0, "tiny", False, -0.4),
    "HIS": ("H", "Histidine", "positive", 0, "medium", True, -3.2),
    "ILE": ("I", "Isoleucine", "nonpolar", 0, "medium", False, 4.5),
    "LEU": ("L", "Leucine", "nonpolar", 0, "medium", False, 3.8),
    "LYS": ("K", "Lysine", "positive", 1, "large", False, -3.9),
    "MET": ("M", "Methionine", "nonpolar", 0, "medium", False, 1.9),
    "PHE": ("F", "Phenylalanine", "nonpolar", 0, "large", True, 2.8),
    "PRO": ("P", "Proline", "nonpolar", 0, "small", False, -1.6),
    "SER": ("S", "Serine", "polar", 0, "tiny", False, -0.8),
    "THR": ("T", "Threonine", "polar", 0, "small", False, -0.7),
    "TRP": ("W", "Tryptophan", "nonpolar", 0, "large", True, -0.9),
    "TYR": ("Y", "Tyrosine", "polar", 0, "large", True, -1.3),
    "VAL": ("V", "Valine", "nonpolar", 0, "small", False, 4.2),
}
assert set(RESIDUE_TYPES) == set(config.STANDARD_AA)


def residue_type_frame() -> pd.DataFrame:
    rows = [
        {"code3": k, "code1": v[0], "name": v[1], "polarity": v[2], "charge": v[3],
         "size_class": v[4], "is_aromatic": v[5], "kd_hydropathy": v[6],
         "max_asa_a2": config.MAX_ASA[k]}
        for k, v in sorted(RESIDUE_TYPES.items())
    ]
    return pd.DataFrame(rows)
