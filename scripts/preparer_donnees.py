"""Prépare le jeu de séjours de démonstration à partir d'une sortie CSV de Synthea.

Synthea simule des parcours de soins américains complets. On n'en garde que
les passages aux urgences et les hospitalisations des derniers mois, auxquels on
attribue une unité fonctionnelle (UF) d'un hôpital fictif selon le motif.

Les fichiers produits (data/synthea/) sont versionnés : la démonstration se lance
sans Java ni Synthea. Ce script ne sert qu'à les régénérer.

Exemple :
    java -jar synthea-with-dependencies.jar -p 5000 -s 2026 -cs 2026 \
        --exporter.csv.export=true --exporter.fhir.export=false Massachusetts
    python scripts/preparer_donnees.py --synthea output/csv --mois 12
"""

from __future__ import annotations

import argparse
import csv
import re
from datetime import datetime, timedelta
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
SORTIE_PAR_DEFAUT = RACINE / "data" / "synthea"
PREMIER_IPP = 10_000_001

# Attribution de l'UF d'hébergement : la première règle dont un mot-clé apparaît
# dans le libellé ou le motif de la rencontre Synthea l'emporte.
REGLES_UF = [
    ("1020", ("intensive care",)),
    ("4010", ("obstetric", "pregnancy", "labor", "delivery", "childbirth")),
    ("2050", ("drug rehabilitation", "detoxification", "drug abuse", "overdose", "alcohol")),
    ("3010", ("surgical", "surgery", "appendicitis", "fracture", "transplant", "laceration")),
    ("2010", ("heart", "cardiac", "myocardial", "coronary", "atrial")),
    ("2020", ("lung", "asthma", "pulmonary", "pneumonia", "bronchitis", "respiratory")),
    ("2030", ("seizure", "stroke", "migraine", "concussion", "brain", "epilep")),
]
UF_URGENCES = "1010"
UF_MEDECINE = "2040"


def nettoyer_nom(valeur: str) -> str:
    """Retire les suffixes numériques que Synthea ajoute aux noms (« Walter473 »)."""
    return re.sub(r"\d+", "", valeur).strip()


def lire_date(valeur: str) -> datetime | None:
    """Convertit un horodatage ISO Synthea (UTC, suffixe Z) en datetime naïf."""
    return datetime.fromisoformat(valeur.replace("Z", "")) if valeur else None


def attribuer_uf(rencontre: dict) -> str:
    """Choisit l'UF d'après la classe de rencontre puis les mots-clés du motif."""
    texte = f"{rencontre['DESCRIPTION']} {rencontre['REASONDESCRIPTION']}".lower()
    for code_uf, mots in REGLES_UF:
        if any(mot in texte for mot in mots):
            # Une urgence obstétricale reste en maternité ; les autres urgences
            # restent aux urgences, quel que soit le motif
            if rencontre["ENCOUNTERCLASS"] == "emergency" and code_uf != "4010":
                return UF_URGENCES
            return code_uf
    return UF_URGENCES if rencontre["ENCOUNTERCLASS"] == "emergency" else UF_MEDECINE


def type_admission(rencontre: dict, code_uf: str, passage_urgences_recent: bool) -> str:
    """Table HL7 0007 : E urgence, L accouchement, R programmée."""
    if code_uf == "4010":
        return "L"
    if rencontre["ENCOUNTERCLASS"] == "emergency" or passage_urgences_recent:
        return "E"
    return "R"


def preparer(dossier_synthea: Path, mois: int, sortie: Path) -> tuple[int, int]:
    """Lit patients.csv et encounters.csv, écrit patients.csv et sejours.csv ; renvoie les volumes."""
    with open(dossier_synthea / "patients.csv", encoding="utf-8") as f:
        patients = {p["Id"]: p for p in csv.DictReader(f)}
    with open(dossier_synthea / "encounters.csv", encoding="utf-8") as f:
        rencontres = [r for r in csv.DictReader(f) if r["ENCOUNTERCLASS"] in ("inpatient", "emergency")]

    # Fenêtre : les N derniers mois avant la rencontre la plus récente
    reference = max(lire_date(r["START"]) for r in rencontres)
    debut_fenetre = reference - timedelta(days=round(mois * 30.4))
    rencontres = sorted(
        (r for r in rencontres if lire_date(r["START"]) >= debut_fenetre),
        key=lambda r: r["START"],
    )

    # Dernier passage aux urgences de chaque patient, pour qualifier le mode d'entrée
    dernier_passage: dict[str, datetime] = {}
    sejours = []
    for numero, r in enumerate(rencontres, start=1):
        debut, fin = lire_date(r["START"]), lire_date(r["STOP"])
        code_uf = attribuer_uf(r)
        passage = dernier_passage.get(r["PATIENT"])
        venu_des_urgences = passage is not None and debut - passage <= timedelta(hours=24)
        if r["ENCOUNTERCLASS"] == "emergency":
            dernier_passage[r["PATIENT"]] = debut
        # Décès survenu pendant le séjour : mode de sortie « décès » (dates ISO comparables en texte)
        date_deces = patients[r["PATIENT"]]["DEATHDATE"]
        decede_pendant = bool(date_deces) and fin is not None and f"{debut:%F}" <= date_deces <= f"{fin:%F}"
        sejours.append(
            {
                "nda": f"{debut:%Y}{numero:06d}",
                "patient_synthea": r["PATIENT"],
                "classe": "E" if r["ENCOUNTERCLASS"] == "emergency" else "I",
                "uf_code": code_uf,
                "type_admission": type_admission(r, code_uf, venu_des_urgences),
                "debut": debut.isoformat(timespec="seconds"),
                # Un séjour qui se termine après la date de référence est encore en cours
                "fin": fin.isoformat(timespec="seconds") if fin and fin <= reference else "",
                "mode_sortie": "20" if decede_pendant else "01",
                "motif": r["REASONDESCRIPTION"] or r["DESCRIPTION"],
            }
        )

    # IPP séquentiels, attribués dans l'ordre d'arrivée des patients
    ipp: dict[str, str] = {}
    for s in sejours:
        ipp.setdefault(s["patient_synthea"], str(PREMIER_IPP + len(ipp)))
        s["ipp"] = ipp[s.pop("patient_synthea")]

    sortie.mkdir(parents=True, exist_ok=True)
    with open(sortie / "patients.csv", "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f)
        ecrivain.writerow(
            ["ipp", "nom", "prenom", "date_naissance", "sexe", "adresse", "ville", "code_postal"]
        )
        for id_synthea, numero_ipp in ipp.items():
            p = patients[id_synthea]
            ecrivain.writerow(
                [
                    numero_ipp,
                    nettoyer_nom(p["LAST"]),
                    nettoyer_nom(p["FIRST"]),
                    p["BIRTHDATE"],
                    p["GENDER"],
                    p["ADDRESS"],
                    p["CITY"],
                    p["ZIP"],
                ]
            )
    colonnes = ["nda", "ipp", "classe", "uf_code", "type_admission", "debut", "fin", "mode_sortie", "motif"]
    with open(sortie / "sejours.csv", "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.DictWriter(f, fieldnames=colonnes)
        ecrivain.writeheader()
        ecrivain.writerows(sejours)
    return len(ipp), len(sejours)


def main() -> None:
    """Point d'entrée en ligne de commande."""
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--synthea", type=Path, required=True, help="dossier output/csv de Synthea")
    parseur.add_argument("--mois", type=int, default=12, help="profondeur d'historique conservée")
    parseur.add_argument("--sortie", type=Path, default=SORTIE_PAR_DEFAUT)
    args = parseur.parse_args()
    nb_patients, nb_sejours = preparer(args.synthea, args.mois, args.sortie)
    print(f"{nb_sejours} séjours pour {nb_patients} patients écrits dans {args.sortie}")


if __name__ == "__main__":
    main()
