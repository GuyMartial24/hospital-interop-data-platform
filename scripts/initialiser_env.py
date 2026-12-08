"""Crée ou complète le fichier .env à partir de .env.example, avec des secrets aléatoires.

Chaque valeur « a_remplacer » reçoit un secret généré localement : aucun secret
n'est écrit dans le code ni versionné. Un .env existant n'est jamais écrasé :
seules les variables apparues depuis dans .env.example y sont ajoutées, ce qui
permet de mettre à jour le dépôt sans perdre ses secrets (dont la clé de
pseudonymisation, impossible à recalculer).

Lancement : python scripts/initialiser_env.py
"""

from __future__ import annotations

import secrets
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MARQUEUR = "a_remplacer"


def nom_variable(ligne: str) -> str | None:
    """Nom de la variable définie par une ligne « NOM=valeur », None pour un commentaire."""
    ligne = ligne.strip()
    if not ligne or ligne.startswith("#") or "=" not in ligne:
        return None
    return ligne.split("=", 1)[0].strip()


def avec_secret(ligne: str) -> str:
    """Remplace le marqueur « a_remplacer » d'une ligne par un secret aléatoire distinct."""
    if ligne.endswith(f"={MARQUEUR}"):
        return ligne.replace(MARQUEUR, secrets.token_urlsafe(32))
    return ligne


def main() -> None:
    """Écrit .env s'il n'existe pas, sinon y ajoute les variables manquantes."""
    cible = RACINE / ".env"
    modele = (RACINE / ".env.example").read_text(encoding="utf-8").splitlines()

    if not cible.exists():
        cible.write_text("\n".join(avec_secret(ligne) for ligne in modele) + "\n", encoding="utf-8")
        print(".env créé avec des secrets aléatoires")
        return

    existantes = {nom_variable(ligne) for ligne in cible.read_text(encoding="utf-8").splitlines()}
    ajouts = [avec_secret(ligne) for ligne in modele if nom_variable(ligne) not in existantes | {None}]
    if not ajouts:
        print(".env est à jour : rien à faire")
        return
    with cible.open("a", encoding="utf-8") as fichier:
        fichier.write("\n# Variables ajoutées par scripts/initialiser_env.py\n" + "\n".join(ajouts) + "\n")
    print(f".env complété : {', '.join(nom_variable(ligne) for ligne in ajouts)}")


if __name__ == "__main__":
    main()
