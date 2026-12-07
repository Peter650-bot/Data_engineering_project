"""mmCIF (raw) -> one row per modelled amino-acid residue of the target chains.

Numbering: each residue carries BOTH its author number (auth_seq_id + insertion
code, which CryptoBench uses) and its position in the entity sequence
(label_seq_id, which PDBe and the RCSB CATH ranges use). Carrying both is
what lets the three sources be joined without positional guesswork.

Modified residues (MSE, SEP, ...) are kept under their parent amino acid
(BR4), with the observed name preserved. Residues whose parent is unknown
(UNK) keep a null residue type, so the accepted-values test sets them aside.

SASA context (BR3): all polymer residues of the CryptoBench chains of this
apo structure, computed together; waters, ions and ligands are excluded.
"""
from __future__ import annotations

import functools
from pathlib import Path
from typing import List, Optional, Sequence

import gemmi
import numpy as np
import pandas as pd

from src.transform.sasa import shrake_rupley

ONE_TO_THREE = {
    "A": "ALA", "R": "ARG", "N": "ASN", "D": "ASP", "C": "CYS", "Q": "GLN", "E": "GLU",
    "G": "GLY", "H": "HIS", "I": "ILE", "L": "LEU", "K": "LYS", "M": "MET", "F": "PHE",
    "P": "PRO", "S": "SER", "T": "THR", "W": "TRP", "Y": "TYR", "V": "VAL",
}

COLUMNS = ["pdb_id", "auth_chain", "auth_seq_id", "ins_code", "label_seq_id", "entity_id",
           "resname_observed", "resname", "is_modified", "n_atoms", "sasa_a2"]


@functools.lru_cache(maxsize=None)
def parent_residue(name: str) -> Optional[str]:
    """The standard amino acid a residue name stands for, or None if unknown.

    gemmi's chemical component table gives a modified amino acid its parent's
    one-letter code in lower case (MSE -> 'm'); the 20 standard ones are upper case.
    """
    info = gemmi.find_tabulated_residue(name)
    if info is None or not info.is_amino_acid():
        return None
    return ONE_TO_THREE.get((info.one_letter_code or " ").strip().upper())


def residues_from_mmcif(path: Path, pdb_id: str, chains: Sequence[str]) -> pd.DataFrame:
    st = gemmi.read_structure(str(path))
    st.setup_entities()
    st.remove_alternative_conformations()
    st.remove_hydrogens()
    model = st[0]
    wanted = set(chains)

    rows: List[dict] = []
    xyz: List[tuple] = []
    elements: List[str] = []
    owner: List[int] = []
    for chain in model:
        if chain.name not in wanted:
            continue
        for res in chain.get_polymer():
            info = gemmi.find_tabulated_residue(res.name)
            if info is not None and not info.is_amino_acid():
                continue  # nucleotides in a mixed polymer
            idx = len(rows)
            for atom in res:
                p = atom.pos
                xyz.append((p.x, p.y, p.z))
                elements.append(atom.element.name.upper())
                owner.append(idx)
            parent = parent_residue(res.name)
            rows.append({
                "pdb_id": pdb_id,
                "auth_chain": chain.name,
                "auth_seq_id": int(res.seqid.num),
                "ins_code": res.seqid.icode.strip(),
                "label_seq_id": int(res.label_seq) if res.label_seq is not None else None,
                "entity_id": res.entity_id or None,
                "resname_observed": res.name,
                "resname": parent,
                "is_modified": parent is not None and parent != res.name,
                "n_atoms": len(res),
            })
    if not rows:
        return pd.DataFrame(columns=COLUMNS)
    atom_sasa = shrake_rupley(np.array(xyz), elements)
    res_sasa = np.bincount(np.array(owner), weights=atom_sasa, minlength=len(rows))
    df = pd.DataFrame(rows)
    df["sasa_a2"] = res_sasa
    return df[COLUMNS]
