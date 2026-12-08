"""Crée le fichier .env à partir de .env.example, avec des secrets aléatoires.

Chaque valeur « a_remplacer » reçoit un secret généré localement : aucun secret
n'est écrit dans le code ni versionné. Un .env existant n'est jamais écrasé.

Lancement : python scripts/initialiser_env.py
"""

from __future__ import annotations

import secrets
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MARQUEUR = "a_remplacer"


def main() -> None:
    """Écrit .env en remplaçant chaque marqueur par un secret distinct."""
    cible = RACINE / ".env"
    if cible.exists():
        print(".env existe déjà : rien à faire")
        return
    lignes = (RACINE / ".env.example").read_text(encoding="utf-8").splitlines()
    sortie = [
        ligne.replace(MARQUEUR, secrets.token_urlsafe(32)) if ligne.endswith(f"={MARQUEUR}") else ligne
        for ligne in lignes
    ]
    cible.write_text("\n".join(sortie) + "\n", encoding="utf-8")
    print(".env créé avec des secrets aléatoires")


if __name__ == "__main__":
    main()
