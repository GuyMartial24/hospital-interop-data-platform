"""Récepteur MLLP : reçoit les messages HL7 v2, les conserve en bronze, acquitte.

Règle centrale, « enregistrer puis acquitter » : l'ACK AA n'est envoyé qu'une fois
le message écrit en base. Si l'écriture échoue, l'émetteur reçoit un AE et
renverra le message : rien ne se perd entre le système émetteur et l'entrepôt.

Les journaux ne contiennent aucune donnée patient : seulement le type de message,
l'identifiant de contrôle et l'acquittement.

Lancement : python -m interop.listener
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
import signal
from dataclasses import dataclass
from typing import Protocol

from psycopg_pool import AsyncConnectionPool

from interop import mllp
from interop.hl7v2 import (
    ERR_APPLICATION,
    EnTete,
    ErreurMessageInvalide,
    construire_ack,
    lire_en_tete,
    valider,
)

journal = logging.getLogger("listener")

# Code HL7 (table 0357) pour un message qui n'a pas pu être lu du tout
ERR_MESSAGE_ILLISIBLE = "100"


@dataclass(frozen=True)
class Reception:
    """Un message reçu et le verdict d'acceptation qui lui a été donné."""

    adresse_emetteur: str
    message_brut: str
    en_tete: EnTete | None  # None si le message était illisible
    code_ack: str  # AA, AE ou AR
    detail_ack: str


class Depot(Protocol):
    """Interface de stockage des réceptions (Postgres en production, mémoire en test)."""

    async def enregistrer(self, reception: Reception) -> int | None:
        """Écrit la réception ; renvoie son id, ou None si c'est un doublon déjà accepté."""


class DepotPostgres:
    """Écriture des réceptions dans la table bronze.hl7_messages."""

    # ON CONFLICT s'appuie sur l'index unique partiel (émetteur, MSH-10) des
    # messages acceptés : un renvoi du même message n'est pas enregistré deux fois.
    REQUETE = """
        INSERT INTO bronze.hl7_messages (
            adresse_emetteur, id_controle, application_emettrice, type_message, evenement,
            message_brut, empreinte_sha256, code_ack, detail_ack, statut_routage)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (application_emettrice, id_controle) WHERE code_ack = 'AA' DO NOTHING
        RETURNING id
    """

    def __init__(self, pool: AsyncConnectionPool):
        """Garde le pool de connexions partagé par toutes les connexions MLLP."""
        self.pool = pool

    async def enregistrer(self, reception: Reception) -> int | None:
        """Insère la réception (validée à la sortie du bloc) ; None si doublon."""
        e = reception.en_tete
        valeurs = (
            reception.adresse_emetteur,
            e.id_controle if e else None,
            e.application_emettrice if e else None,
            e.type_message if e else None,
            e.evenement if e else None,
            reception.message_brut,
            hashlib.sha256(reception.message_brut.encode("utf-8")).hexdigest(),
            reception.code_ack,
            reception.detail_ack or None,
            # Seuls les messages acceptés partiront vers FHIR
            "a_router" if reception.code_ack == "AA" else "sans_objet",
        )
        async with self.pool.connection() as connexion:
            curseur = await connexion.execute(self.REQUETE, valeurs)
            ligne = await curseur.fetchone()
        return ligne[0] if ligne else None


def _en_tete_si_possible(brut: str) -> EnTete | None:
    """Lit l'en-tête d'un message rejeté, pour que l'ACK référence son MSH-10."""
    try:
        return lire_en_tete(brut)
    except Exception:
        return None


async def traiter_message(brut: str, adresse: str, depot: Depot) -> str:
    """Valide le message, l'enregistre, et renvoie l'ACK à retourner à l'émetteur."""
    code_erreur = None
    try:
        en_tete = valider(brut)
        code, texte = "AA", ""
    except ErreurMessageInvalide as exc:
        # Message lisible mais non conforme : AE (à corriger) ou AR (hors périmètre)
        en_tete = _en_tete_si_possible(brut)
        code, texte, code_erreur = exc.code_ack, str(exc), exc.code_erreur
    except Exception as exc:
        # Message illisible : il est tout de même conservé, pour l'analyse
        en_tete = None
        code, texte, code_erreur = "AR", f"message illisible : {exc}", ERR_MESSAGE_ILLISIBLE

    # Tout message reçu est tracé en bronze, y compris les rejets
    reception = Reception(adresse, brut, en_tete, code, texte)
    try:
        identifiant = await depot.enregistrer(reception)
    except Exception:
        journal.exception("écriture en base impossible")
        return construire_ack(en_tete, "AE", "erreur interne, renvoyer le message", ERR_APPLICATION)

    if en_tete:
        libelle = f"{en_tete.type_message}^{en_tete.evenement} ctrl={en_tete.id_controle}"
    else:
        libelle = "message illisible"
    if code == "AA" and identifiant is None:
        journal.info("%s de %s -> AA (doublon déjà reçu, ignoré)", libelle, adresse)
    elif code == "AA":
        journal.info("%s de %s -> AA (bronze id=%s)", libelle, adresse, identifiant)
    else:
        journal.warning("%s de %s -> %s : %s", libelle, adresse, code, texte)
    return construire_ack(en_tete, code, texte, code_erreur)


async def gerer_connexion(
    lecteur: asyncio.StreamReader, ecrivain: asyncio.StreamWriter, depot: Depot
) -> None:
    """Traite les messages d'une connexion TCP, un ACK par message, jusqu'à sa fermeture."""
    pair = ecrivain.get_extra_info("peername")
    adresse = f"{pair[0]}:{pair[1]}" if pair else "inconnue"
    journal.debug("connexion de %s", adresse)
    try:
        while (brut := await mllp.lire_message(lecteur)) is not None:
            ack = await traiter_message(brut, adresse, depot)
            ecrivain.write(mllp.encadrer(ack))
            await ecrivain.drain()
    except mllp.ErreurMLLP as exc:
        journal.warning("trame invalide de %s : %s, connexion fermée", adresse, exc)
    except ConnectionError:
        pass  # l'émetteur a coupé la connexion : rien à acquitter
    finally:
        ecrivain.close()
        journal.debug("déconnexion de %s", adresse)


async def principal() -> None:
    """Ouvre le pool Postgres puis écoute sur MLLP_PORT jusqu'à SIGTERM ou SIGINT."""
    port = int(os.environ.get("MLLP_PORT", "2575"))
    pool = AsyncConnectionPool(
        os.environ["DATABASE_URL"],
        min_size=1,
        max_size=5,
        open=False,
        # Vérifie chaque connexion avant usage : après un redémarrage de PostgreSQL, les
        # connexions mortes sont remplacées au lieu de faire échouer un message (ACK AE)
        check=AsyncConnectionPool.check_connection,
    )
    async with pool:
        await pool.wait()
        depot = DepotPostgres(pool)
        serveur = await asyncio.start_server(
            lambda r, w: gerer_connexion(r, w, depot),
            host="0.0.0.0",  # écoute dans le conteneur ; seul le port publié par Docker est exposé
            port=port,
            limit=mllp.TAILLE_MAX,
        )
        journal.info("récepteur MLLP à l'écoute sur le port %s", port)

        # Arrêt propre sur docker stop (SIGTERM) ; non disponible sous Windows
        arret = asyncio.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            with contextlib.suppress(NotImplementedError):
                asyncio.get_running_loop().add_signal_handler(sig, arret.set)
        async with serveur:
            await arret.wait()
        journal.info("arrêt du récepteur")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(principal())
