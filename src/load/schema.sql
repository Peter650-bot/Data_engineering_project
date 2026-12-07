-- Star schema of the cryptic-site warehouse (DuckDB).
-- Grain of fact_residue: one row per modelled amino-acid residue of an apo
-- chain annotated in CryptoBench, that passed every quarantine test.

CREATE TABLE dim_protein (
    protein_key            INTEGER PRIMARY KEY,
    pdb_id                 VARCHAR NOT NULL,
    auth_chain             VARCHAR NOT NULL,
    entity_id              VARCHAR,
    asym_id                VARCHAR,
    uniprot_id             VARCHAR,
    title                  VARCHAR,
    organism               VARCHAR,
    method                 VARCHAR,
    resolution_a           DOUBLE,
    release_date           DATE,
    release_year           INTEGER,
    pfam_id                VARCHAR,
    pfam_name              VARCHAR,
    seq_length             INTEGER,
    n_observed_residues    INTEGER,
    n_unmodelled_residues  INTEGER,
    n_holo_partners        INTEGER,
    n_labelled_residues    INTEGER,
    label_match_rate       DOUBLE,
    n_residues_loaded      INTEGER,
    n_cryptic_loaded       INTEGER,
    UNIQUE (pdb_id, auth_chain)
);

CREATE TABLE dim_residue_type (
    residue_type_key  INTEGER PRIMARY KEY,
    code3             VARCHAR NOT NULL UNIQUE,
    code1             VARCHAR NOT NULL,
    name              VARCHAR NOT NULL,
    polarity          VARCHAR NOT NULL,
    charge            INTEGER NOT NULL,
    size_class        VARCHAR NOT NULL,
    is_aromatic       BOOLEAN NOT NULL,
    kd_hydropathy     DOUBLE NOT NULL,
    max_asa_a2        DOUBLE NOT NULL
);

CREATE TABLE dim_family (
    family_key         INTEGER PRIMARY KEY,
    superfamily_id     VARCHAR NOT NULL UNIQUE,
    superfamily_name   VARCHAR,
    class_id           VARCHAR,
    class_name         VARCHAR,
    architecture_id    VARCHAR,
    architecture_name  VARCHAR,
    topology_id        VARCHAR,
    topology_name      VARCHAR
);

CREATE TABLE fact_residue (
    residue_key         INTEGER PRIMARY KEY,
    protein_key         INTEGER NOT NULL REFERENCES dim_protein (protein_key),
    residue_type_key    INTEGER NOT NULL REFERENCES dim_residue_type (residue_type_key),
    family_key          INTEGER NOT NULL REFERENCES dim_family (family_key),
    auth_seq_id         INTEGER NOT NULL,
    ins_code            VARCHAR NOT NULL,
    label_seq_id        INTEGER,
    resname_observed    VARCHAR NOT NULL,
    is_modified         BOOLEAN NOT NULL,
    cath_domain_id      VARCHAR,
    is_cryptic          BOOLEAN NOT NULL,
    n_partners_marking  INTEGER NOT NULL,
    label_support       DOUBLE,
    sasa_a2             DOUBLE NOT NULL,
    rel_exposure        DOUBLE NOT NULL,
    exposure_class      VARCHAR NOT NULL,
    conservation_score  DOUBLE NOT NULL,
    UNIQUE (protein_key, auth_seq_id, ins_code)
);
