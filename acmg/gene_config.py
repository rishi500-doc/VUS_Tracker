"""
ACMG Gene Configuration — Curated, clinically validated gene list.

CLINICAL SAFETY NOTE:
- PP2 may ONLY be triggered for genes listed here with missense_mechanism=True.
- If a gene is absent from this list, PP2 MUST NOT be applied.
- This is a safety gate, not a feature.

Sources:
  - ClinGen Gene–Disease Validity Curation
  - ACMG/AMP 2015 Guidelines
  - Published gene-specific ACMG guidelines (e.g., SCN1A, BRCA1/2)

HOW TO UPDATE:
  - Only a clinical genomics specialist should add/modify entries.
  - Each entry must cite a published source.
  - missense_mechanism=True means missense variants are a known disease mechanism.
  - lof_mechanism=True means LOF variants are a known disease mechanism (for PVS1).
"""

GENE_CONFIG = {
    # ── BRCA genes ──────────────────────────────────────────────────────────
    "BRCA1": {
        "missense_mechanism": False,   # BRCA1 disease = LOF/truncating, not missense
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen BRCA expert panel"
    },
    "BRCA2": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen BRCA expert panel"
    },

    # ── Channelopathy genes ──────────────────────────────────────────────────
    "SCN1A": {
        "missense_mechanism": True,    # Dravet syndrome caused by missense
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen SCN1A expert panel; PMID:29946433"
    },
    "SCN2A": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "validity": "Strong",
        "source": "PMID:28942078"
    },
    "SCN3A": {
        "missense_mechanism": True,    # Missense variants in SCN3A linked to neonatal epilepsy
        "lof_mechanism": False,
        "validity": "Moderate",
        "source": "ClinGen SCN3A curation; PMID:30605051"
    },
    "SCN5A": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen; Brugada syndrome"
    },
    "KCNQ1": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "Long QT syndrome; PMID:23591039"
    },
    "KCNH2": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "Long QT syndrome; ClinGen"
    },

    # ── Tumor suppressor genes ───────────────────────────────────────────────
    "TP53": {
        "missense_mechanism": True,    # GOF/LOF missense both disease-causing
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen TP53 expert panel"
    },
    "RB1": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen"
    },
    "APC": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen FAP expert panel"
    },
    "MLH1": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen MMR expert panel"
    },
    "MSH2": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen MMR expert panel"
    },
    "MSH6": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen MMR expert panel"
    },

    # ── Neurodevelopmental ───────────────────────────────────────────────────
    "MECP2": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "Rett syndrome; ClinGen"
    },
    "CDKL5": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "PMID:29526814"
    },
    "PTEN": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen PTEN expert panel"
    },

    # ── Dystrophinopathies ───────────────────────────────────────────────────
    "DMD": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "source": "ClinGen; Duchenne/Becker"
    },

    # ── Metabolic ────────────────────────────────────────────────────────────
    "CFTR": {
        "missense_mechanism": True,    # Missense (e.g., F508del) is major mechanism
        "lof_mechanism": True,
        "validity": "Definitive",
        "source": "ClinGen CFTR expert panel"
    },
    "LDLR": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "FH; ClinGen"
    },
    "ATP7B": {
        "missible_mechanism": True,
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "Wilson disease; PMID:8889585"
    },

    # ── Cardiomyopathies ─────────────────────────────────────────────────────
    "MYBPC3": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen HCM expert panel"
    },
    "MYH7": {
        "missense_mechanism": True,
        "lof_mechanism": False,
        "source": "ClinGen HCM expert panel"
    },
    "LMNA": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen DCM expert panel"
    },

    # ── Skeletal / connective tissue ─────────────────────────────────────────
    "FBN1": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "ClinGen Marfan expert panel"
    },
    "COL1A1": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "Osteogenesis Imperfecta; PMID"
    },
    "COL1A2": {
        "missense_mechanism": True,
        "lof_mechanism": True,
        "source": "Osteogenesis Imperfecta"
    },

    # ── Other critical genes ─────────────────────────────────────────────────
    "ATM": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "source": "ClinGen; ataxia-telangiectasia"
    },
    "PALB2": {
        "missense_mechanism": False,
        "lof_mechanism": True,
        "source": "ClinGen"
    },
    "RET": {
        "missense_mechanism": True,    # GOF missense → MEN2
        "lof_mechanism": True,
        "source": "MEN2; ClinGen"
    },
}


def get_gene_config(gene: str) -> dict:
    """
    Return the curated config for a gene (case-insensitive).
    Returns an empty dict if not found — callers MUST treat missing = no rule.
    """
    if not gene:
        return {}
    return GENE_CONFIG.get(gene.strip().upper(), {})


def gene_has_missense_mechanism(gene: str) -> bool:
    """
    Returns True ONLY if the gene is curated AND missense is a known disease mechanism.
    Returns False for unknown genes (safety-first).
    """
    config = get_gene_config(gene)
    if not config:
        return False   # Unknown gene → do NOT apply PP2
    return bool(config.get("missense_mechanism", False))


def gene_has_lof_mechanism(gene: str) -> bool:
    """
    Returns True ONLY if the gene is curated AND LOF is a known disease mechanism.
    Returns False for unknown genes (safety-first).
    """
    config = get_gene_config(gene)
    if not config:
        return False
    return bool(config.get("lof_mechanism", False))


def get_gene_validity(gene: str) -> str:
    """
    Returns ClinGen validity status for a gene.
    Returns 'No Known Relationship' for un-curated genes to trigger safety gates.
    """
    config = get_gene_config(gene)
    if not config:
        return "No Known Relationship"
    return str(config.get("validity", "Moderate"))
