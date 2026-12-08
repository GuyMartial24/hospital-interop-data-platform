"""Vérifie que chaque fonction et classe du projet, privée comprise, a une docstring.

Ruff (règles D, PEP 257) ne contrôle que les éléments publics ; ce script couvre
aussi les fonctions privées (préfixe « _ »), pour que le rôle de chaque fonction
soit documenté et la maintenance facilitée. Utilisé par la CI.

Lancement : python scripts/verifier_docstrings.py
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
DOSSIERS = ["interop", "scripts", "tests", "airflow", "services", "tableaux", "assistant"]
EXCLUS = {".venv", "__pycache__", "dbt_packages", "target", "logs"}


def elements_sans_docstring(fichier: Path) -> list[str]:
    """Liste les fonctions et classes d'un fichier dépourvues de docstring."""
    arbre = ast.parse(fichier.read_text(encoding="utf-8"), filename=str(fichier))
    types = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    return [
        f"{fichier.relative_to(RACINE)}:{noeud.lineno} {noeud.name}"
        for noeud in ast.walk(arbre)
        if isinstance(noeud, types) and not ast.get_docstring(noeud)
    ]


def main() -> int:
    """Parcourt les dossiers du projet et renvoie 1 si une docstring manque."""
    manquants = []
    for dossier in DOSSIERS:
        for fichier in sorted((RACINE / dossier).rglob("*.py")):
            if not EXCLUS.intersection(fichier.parts):
                manquants.extend(elements_sans_docstring(fichier))
    for ligne in manquants:
        print(f"docstring manquante : {ligne}")
    print(f"{len(manquants)} élément(s) sans docstring")
    return 1 if manquants else 0


if __name__ == "__main__":
    sys.exit(main())
