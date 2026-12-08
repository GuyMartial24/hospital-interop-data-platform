"""Extraction incrémentale du serveur FHIR vers la couche bronze de l'entrepôt.

Les ressources FHIR (déjà pseudonymisées) sont copiées telles quelles, en JSON,
dans bronze_fhir.ressources : c'est le point d'entrée des modèles dbt.

Extraction incrémentale : pour chaque type de ressource, seules les ressources
modifiées depuis la plus récente déjà extraite sont demandées (_lastUpdated=ge...).

Pagination par curseur : chaque requête redemande les ressources modifiées à
partir de la dernière date lue, au lieu de suivre les liens « next ». C'est plus
robuste sur de gros volumes, et cela contourne une erreur de HAPI FHIR 9.0.0
au-delà de 2 000 résultats paginés.
Une ressource déjà présente est remplacée si sa version est plus récente : un
séjour admis (A01) puis clos (A03) n'occupe qu'une ligne, dans son dernier état.

Cette extraction tourne avec le rôle « entrepot », qui n'a pas accès aux
messages HL7 identifiants de la zone d'interopérabilité.

Lancement : python -m interop.extraction_fhir
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime

import httpx
import psycopg

journal = logging.getLogger("extraction_fhir")

TYPES_RESSOURCES = ("Patient", "Location", "Encounter")
TAILLE_PAGE = 500
ENTETES = {"Accept": "application/fhir+json", "Cache-Control": "no-cache"}

CREATION = """
    CREATE TABLE IF NOT EXISTS bronze_fhir.ressources (
        type_ressource text        NOT NULL,
        id_ressource   text        NOT NULL,
        version        integer     NOT NULL,
        maj_le         timestamptz NOT NULL,   -- meta.lastUpdated côté serveur FHIR
        contenu        jsonb       NOT NULL,   -- ressource FHIR complète, pseudonymisée
        extrait_le     timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY (type_ressource, id_ressource)
    );
    CREATE INDEX IF NOT EXISTS ix_ressources_maj ON bronze_fhir.ressources (type_ressource, maj_le);
"""
DERNIERE_MAJ = "SELECT max(maj_le) FROM bronze_fhir.ressources WHERE type_ressource = %s"
UPSERT = """
    INSERT INTO bronze_fhir.ressources (type_ressource, id_ressource, version, maj_le, contenu)
    VALUES (%s, %s, %s, %s, %s)
    ON CONFLICT (type_ressource, id_ressource) DO UPDATE
    SET version = EXCLUDED.version, maj_le = EXCLUDED.maj_le,
        contenu = EXCLUDED.contenu, extrait_le = now()
    WHERE EXCLUDED.version > bronze_fhir.ressources.version
"""


class ErreurPagination(Exception):
    """Plus d'une page de ressources partagent la même date de mise à jour : le curseur n'avance plus."""


def page(client: httpx.Client, url: str, depuis: str | None) -> list[dict]:
    """Première page des ressources modifiées à partir de « depuis », triées par date de mise à jour."""
    parametres = {"_count": TAILLE_PAGE, "_sort": "_lastUpdated"}
    if depuis:
        # « ge » plutôt que « gt » : une ressource modifiée dans la même milliseconde n'est pas perdue,
        # et l'upsert ignore celles déjà à jour
        parametres["_lastUpdated"] = f"ge{depuis}"
    reponse = client.get(url, params=parametres, headers=ENTETES)
    reponse.raise_for_status()
    return [e["resource"] for e in reponse.json().get("entry", []) if "resource" in e]


def ligne(ressource: dict) -> tuple:
    """Prépare une ressource FHIR pour l'insertion en bronze_fhir.ressources."""
    meta = ressource.get("meta", {})
    return (
        ressource["resourceType"],
        ressource["id"],
        int(meta.get("versionId", 1)),
        meta["lastUpdated"],
        json.dumps(ressource, ensure_ascii=False),
    )


def extraire_type(
    connexion: psycopg.Connection, client: httpx.Client, url_fhir: str, type_ressource: str
) -> int:
    """Copie les ressources d'un type modifiées depuis la dernière extraction ; renvoie leur nombre."""
    derniere: datetime | None = connexion.execute(DERNIERE_MAJ, (type_ressource,)).fetchone()[0]
    curseur_maj = derniere.isoformat() if derniere else None
    total = 0
    while True:
        ressources = page(client, f"{url_fhir}/{type_ressource}", curseur_maj)
        if ressources:
            with connexion.cursor() as curseur:
                curseur.executemany(UPSERT, [ligne(r) for r in ressources])
            total += len(ressources)
        if len(ressources) < TAILLE_PAGE:
            return total
        suivant = ressources[-1]["meta"]["lastUpdated"]
        if suivant == curseur_maj:
            raise ErreurPagination(f"{type_ressource} : plus de {TAILLE_PAGE} ressources datées {suivant}")
        curseur_maj = suivant


def extraire(url_fhir: str, url_base: str) -> dict[str, int]:
    """Extrait chaque type de ressource dans une transaction ; renvoie le nombre lu par type."""
    bilan = {}
    with httpx.Client(timeout=120) as client, psycopg.connect(url_base) as connexion:
        connexion.execute(CREATION)
        connexion.commit()
        for type_ressource in TYPES_RESSOURCES:
            with connexion.transaction():
                bilan[type_ressource] = extraire_type(connexion, client, url_fhir, type_ressource)
            journal.info("%s : %s ressource(s) lue(s)", type_ressource, bilan[type_ressource])
    return bilan


def main() -> None:
    """Point d'entrée : URL du serveur FHIR et de la base lues dans l'environnement."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    extraire(
        os.environ.get("FHIR_URL", "http://hapi:8080/fhir").rstrip("/"),
        os.environ["ENTREPOT_DATABASE_URL"],
    )


if __name__ == "__main__":
    main()
