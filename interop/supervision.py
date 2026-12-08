"""Supervision des flux HL7 : volumes, acquittements, retard et erreurs de routage.

C'est le tableau de bord de l'équipe d'interopérabilité : il répond à la question
« les flux passent-ils ? », avant même de regarder les données. Le contrôle
échoue (code de sortie 1, tâche Airflow en rouge) si :

  - des messages attendent d'être routés vers FHIR depuis trop longtemps ;
  - des messages sont passés en erreur de routage sur la période ;
  - la part de messages rejetés (AE, AR) dépasse un seuil.

Il s'exécute avec le rôle PostgreSQL « supervision », qui lit les métadonnées
des messages mais pas leur contenu (colonne message_brut inaccessible).

Lancement : python -m interop.supervision
"""

from __future__ import annotations

import logging
import os
import sys
from dataclasses import dataclass

import psycopg

journal = logging.getLogger("supervision")

RETARD_MAX_MIN = int(os.environ.get("SUPERVISION_RETARD_MAX_MIN", "15"))
TAUX_REJET_MAX = float(os.environ.get("SUPERVISION_TAUX_REJET_MAX", "0.05"))
FENETRE_H = int(os.environ.get("SUPERVISION_FENETRE_H", "24"))

INDICATEURS = """
    SELECT
        count(*)                                                        AS recus,
        count(*) FILTER (WHERE code_ack = 'AA')                         AS acceptes,
        count(*) FILTER (WHERE code_ack IN ('AE', 'AR'))                AS rejetes,
        count(*) FILTER (WHERE statut_routage = 'erreur')               AS erreurs_routage,
        (SELECT count(*) FROM bronze.hl7_messages
          WHERE statut_routage = 'a_router')                            AS en_attente,
        (SELECT extract(epoch FROM now() - min(recu_le)) / 60 FROM bronze.hl7_messages
          WHERE statut_routage = 'a_router')                            AS attente_max_min
    FROM bronze.hl7_messages
    WHERE recu_le >= now() - make_interval(hours => %s)
"""
DERNIERES_ERREURS = """
    SELECT id, evenement, id_controle, erreur_routage
    FROM bronze.hl7_messages
    WHERE statut_routage = 'erreur' AND recu_le >= now() - make_interval(hours => %s)
    ORDER BY id DESC
    LIMIT 5
"""


@dataclass(frozen=True)
class Bilan:
    """Indicateurs de santé des flux sur la fenêtre observée."""

    recus: int
    acceptes: int
    rejetes: int
    erreurs_routage: int
    en_attente: int
    attente_max_min: float | None

    @property
    def taux_rejet(self) -> float:
        """Part des messages reçus refusés par le récepteur (AE ou AR)."""
        return self.rejetes / self.recus if self.recus else 0.0


def anomalies(bilan: Bilan) -> list[str]:
    """Liste les seuils dépassés ; une liste vide signifie des flux en bonne santé."""
    problemes = []
    if bilan.attente_max_min is not None and bilan.attente_max_min > RETARD_MAX_MIN:
        problemes.append(
            f"{bilan.en_attente} message(s) en attente de routage, le plus ancien depuis "
            f"{bilan.attente_max_min:.0f} min (seuil {RETARD_MAX_MIN} min) : serveur FHIR ou routeur arrêté ?"
        )
    if bilan.erreurs_routage:
        problemes.append(f"{bilan.erreurs_routage} message(s) en erreur de routage : conversion à corriger")
    if bilan.taux_rejet > TAUX_REJET_MAX:
        problemes.append(
            f"taux de rejet {bilan.taux_rejet:.1%} (seuil {TAUX_REJET_MAX:.0%}) : émetteur à contacter"
        )
    return problemes


def mesurer(url_base: str) -> tuple[Bilan, list[tuple]]:
    """Lit les indicateurs et les dernières erreurs de routage sur la fenêtre."""
    with psycopg.connect(url_base) as connexion:
        bilan = Bilan(*connexion.execute(INDICATEURS, (FENETRE_H,)).fetchone())
        erreurs = connexion.execute(DERNIERES_ERREURS, (FENETRE_H,)).fetchall()
    return bilan, erreurs


def main() -> int:
    """Affiche le bilan des flux et renvoie 1 si un seuil est dépassé."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    bilan, erreurs = mesurer(os.environ["SUPERVISION_DATABASE_URL"])
    journal.info(
        "dernières %s h : %s reçus, %s acceptés, %s rejetés (%.1f %%), "
        "%s en erreur de routage, %s en attente",
        FENETRE_H,
        bilan.recus,
        bilan.acceptes,
        bilan.rejetes,
        bilan.taux_rejet * 100,
        bilan.erreurs_routage,
        bilan.en_attente,
    )
    for identifiant, evenement, controle, detail in erreurs:
        journal.warning(
            "erreur de routage : message %s ADT^%s ctrl=%s : %s", identifiant, evenement, controle, detail
        )
    problemes = anomalies(bilan)
    for probleme in problemes:
        journal.error(probleme)
    if not problemes:
        journal.info("flux en bonne santé")
    return 1 if problemes else 0


if __name__ == "__main__":
    sys.exit(main())
