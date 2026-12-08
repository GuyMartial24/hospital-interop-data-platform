"""Émetteur ADT : simule le logiciel de gestion administrative des patients (GAM).

Trois modes :
  historique  rejoue tous les séjours préparés (A01 à l'admission, A03 à la sortie),
              dans l'ordre chronologique ; identifiants de contrôle déterministes,
              donc un second rejeu est reconnu comme doublon par le récepteur ;
  admission   crée maintenant de nouvelles admissions (démonstration en direct) ;
  erreurs     envoie des messages volontairement défectueux pour montrer AE et AR.

Lancement : python -m interop.emetteur historique --hote localhost --port 2575
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import socket
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from interop import mllp
from interop.hl7v2 import Sejour, construire_adt, lire_ack, maintenant_local

DONNEES = Path(os.environ.get("DONNEES", Path(__file__).resolve().parent.parent / "data"))
DELAI_ACK_S = 10


# ------------------------------------------------------------------ données


def charger_referentiel() -> dict[str, str]:
    """Code UF -> libellé, depuis le référentiel des unités fonctionnelles."""
    with open(DONNEES / "referentiels" / "unites_fonctionnelles.csv", encoding="utf-8") as f:
        return {ligne["code_uf"]: ligne["libelle_uf"] for ligne in csv.DictReader(f)}


def charger_patients() -> dict[str, dict]:
    """IPP -> identité du patient (données synthétiques Synthea)."""
    with open(DONNEES / "synthea" / "patients.csv", encoding="utf-8") as f:
        return {ligne["ipp"]: ligne for ligne in csv.DictReader(f)}


def vers_sejour(patient: dict, ligne: dict, ufs: dict[str, str]) -> Sejour:
    """Assemble l'identité du patient et les données d'un séjour."""
    return Sejour(
        ipp=patient["ipp"],
        nom=patient["nom"],
        prenom=patient["prenom"],
        date_naissance=patient["date_naissance"],
        sexe=patient["sexe"],
        adresse=patient["adresse"],
        ville=patient["ville"],
        code_postal=patient["code_postal"],
        nda=ligne["nda"],
        uf_code=ligne["uf_code"],
        uf_libelle=ufs[ligne["uf_code"]],
        classe=ligne["classe"],
        type_admission=ligne["type_admission"],
        debut=datetime.fromisoformat(ligne["debut"]),
        fin=datetime.fromisoformat(ligne["fin"]) if ligne.get("fin") else None,
        mode_sortie=ligne.get("mode_sortie") or "01",
    )


# -------------------------------------------------------------------- envoi


class Connexion:
    """Connexion MLLP synchrone : un message envoyé, un ACK attendu."""

    def __init__(self, hote: str, port: int):
        """Ouvre la connexion TCP vers le récepteur."""
        self.socket = socket.create_connection((hote, port), timeout=DELAI_ACK_S)
        self.tampon = b""

    def envoyer(self, message: str) -> str:
        """Envoie un message et renvoie l'ACK brut reçu en réponse."""
        self.socket.sendall(mllp.encadrer(message))
        while mllp.FIN not in self.tampon:
            morceau = self.socket.recv(65536)
            if not morceau:
                raise ConnectionError("connexion fermée par le récepteur avant l'ACK")
            self.tampon += morceau
        trame, _, self.tampon = self.tampon.partition(mllp.FIN)
        return trame.lstrip(mllp.DEBUT).decode(mllp.ENCODAGE)

    def fermer(self) -> None:
        """Ferme la connexion TCP."""
        self.socket.close()


def afficher(message: str) -> str:
    """Rend un message HL7 lisible dans un terminal (un segment par ligne)."""
    return "\n    ".join(message.split("\r"))


# -------------------------------------------------------------------- modes


def mode_historique(connexion: Connexion, limite: int | None) -> None:
    """Rejoue les séjours préparés : chaque admission puis chaque sortie, par ordre chronologique."""
    ufs, patients = charger_referentiel(), charger_patients()
    with open(DONNEES / "synthea" / "sejours.csv", encoding="utf-8") as f:
        sejours = [vers_sejour(patients[ligne["ipp"]], ligne, ufs) for ligne in csv.DictReader(f)]
    evenements = [(s.debut, "A01", s) for s in sejours] + [(s.fin, "A03", s) for s in sejours if s.fin]
    evenements.sort(key=lambda e: e[0])
    if limite:
        evenements = evenements[:limite]

    bilan: Counter[str] = Counter()
    for rang, (_, evenement, sejour) in enumerate(evenements, start=1):
        # MSH-10 dérivé du séjour : le même événement garde le même identifiant à chaque rejeu
        ack = connexion.envoyer(construire_adt(sejour, evenement, id_controle=f"{sejour.nda}-{evenement}"))
        code, _, texte = lire_ack(ack)
        bilan[code] += 1
        if code != "AA":
            print(f"  {sejour.nda} {evenement} -> {code} {texte}")
        if rang % 250 == 0 or rang == len(evenements):
            print(f"{rang}/{len(evenements)} messages envoyés, ACK : {dict(bilan)}", flush=True)


def mode_admission(connexion: Connexion, nombre: int, pause: float) -> None:
    """Admet maintenant des patients existants dans des UF tirées au hasard."""
    ufs, patients = charger_referentiel(), charger_patients()
    for _ in range(nombre):
        patient = random.choice(list(patients.values()))
        code_uf = random.choice(list(ufs))
        maintenant = maintenant_local()
        ligne = {
            "nda": f"L{maintenant:%y%m%d%H%M%S}{random.randint(0, 99):02d}",
            "uf_code": code_uf,
            "classe": "E" if code_uf == "1010" else "I",
            "type_admission": "L" if code_uf == "4010" else "E",
            "debut": maintenant.isoformat(),
        }
        message = construire_adt(vers_sejour(patient, ligne, ufs), "A01")
        print(f"\n>>> ADT^A01, admission en {ufs[code_uf]}\n    {afficher(message)}")
        print(f"<<< ACK\n    {afficher(connexion.envoyer(message))}", flush=True)
        time.sleep(pause)


def mode_erreurs(connexion: Connexion) -> None:
    """Montre les trois issues d'un acquittement : AA, AE (à corriger), AR (rejet)."""
    ufs, patients = charger_referentiel(), charger_patients()
    patient = next(iter(patients.values()))
    maintenant = maintenant_local()
    ligne = {
        "nda": f"T{maintenant:%y%m%d%H%M%S}",
        "uf_code": "2040",
        "classe": "I",
        "type_admission": "R",
        "debut": maintenant.isoformat(),
    }
    correct = construire_adt(vers_sejour(patient, ligne, ufs), "A01")
    cas = {
        "message correct": correct,
        "numéro de séjour (PV1-19) absent": correct.replace(f"{ligne['nda']}^^^HOPITAL_DEMO^VN", ""),
        "type de message non pris en charge (ORU^R01)": correct.replace("ADT^A01^ADT_A01", "ORU^R01^ORU_R01"),
        "contenu qui n'est pas du HL7": "BONJOUR",
    }
    for titre, message in cas.items():
        code, _, texte = lire_ack(connexion.envoyer(message))
        print(f"{titre:<48} -> {code} {texte}")


def main() -> None:
    """Point d'entrée en ligne de commande."""
    parseur = argparse.ArgumentParser(description="Émetteur de messages HL7 v2 ADT sur MLLP")
    parseur.add_argument("--hote", default=os.environ.get("MLLP_HOTE", "localhost"))
    parseur.add_argument("--port", type=int, default=int(os.environ.get("MLLP_PORT", "2575")))
    sous = parseur.add_subparsers(dest="mode", required=True)
    historique = sous.add_parser("historique", help="rejoue les séjours préparés")
    historique.add_argument("--limite", type=int, help="nombre maximal de messages")
    admission = sous.add_parser("admission", help="nouvelles admissions en direct")
    admission.add_argument("--nombre", type=int, default=1)
    admission.add_argument("--pause", type=float, default=2.0, help="secondes entre deux admissions")
    sous.add_parser("erreurs", help="messages défectueux pour illustrer AE et AR")
    args = parseur.parse_args()

    try:
        connexion = Connexion(args.hote, args.port)
    except OSError as exc:
        sys.exit(f"récepteur MLLP injoignable sur {args.hote}:{args.port} : {exc}")
    try:
        if args.mode == "historique":
            mode_historique(connexion, args.limite)
        elif args.mode == "admission":
            mode_admission(connexion, args.nombre, args.pause)
        else:
            mode_erreurs(connexion)
    finally:
        connexion.fermer()


if __name__ == "__main__":
    main()
