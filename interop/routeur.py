"""Routeur : achemine les messages acceptés de la couche bronze vers le serveur FHIR.

Fonctionnement, en boucle :
  1. prendre par lots, dans l'ordre d'arrivée, les messages « a_router » ;
  2. pseudonymiser chaque message et le convertir en Bundle FHIR transactionnel ;
  3. l'envoyer au serveur FHIR et noter le résultat dans bronze.

Une erreur passagère (serveur FHIR arrêté, réponse 5xx) interrompt le lot :
le message reste « a_router » et sera repris, dans le même ordre, après une
pause croissante. Une erreur définitive (conversion impossible, réponse 4xx)
place le message en « erreur » avec son motif, pour analyse, sans bloquer la file.

Lancement : python -m interop.routeur
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

import httpx
import psycopg

from interop.fhir import ErreurConversion, convertir
from interop.hl7v2 import ErreurMessageInvalide
from interop.pseudonymisation import Pseudonymiseur

journal = logging.getLogger("routeur")

TAILLE_LOT = int(os.environ.get("TAILLE_LOT", "100"))
PAUSE_S = float(os.environ.get("PAUSE_S", "2"))
PAUSE_MAX_S = 60.0
ENTETES_FHIR = {"Content-Type": "application/fhir+json", "Accept": "application/fhir+json"}

SELECTION = """
    SELECT id, evenement, id_controle, message_brut
    FROM bronze.hl7_messages
    WHERE statut_routage = 'a_router'
    ORDER BY id
    LIMIT %s
    FOR UPDATE SKIP LOCKED
"""
MISE_A_JOUR = """
    UPDATE bronze.hl7_messages
    SET statut_routage = %s, route_le = now(), erreur_routage = %s
    WHERE id = %s
"""


class ErreurPassagere(Exception):
    """Le serveur FHIR est indisponible : le message devra être renvoyé plus tard."""


@dataclass(frozen=True)
class Resultat:
    """Issue de l'acheminement d'un message : statut bronze et détail éventuel."""

    statut: str  # route ou erreur
    detail: str | None = None


def acheminer(client: httpx.Client, url_fhir: str, brut: str, pseudonymiseur: Pseudonymiseur) -> Resultat:
    """Convertit un message et l'envoie au serveur FHIR ; lève ErreurPassagere si à reprendre."""
    try:
        bundle = convertir(brut, pseudonymiseur)
    except (ErreurConversion, ErreurMessageInvalide, ValueError) as exc:
        return Resultat("erreur", f"conversion impossible : {exc}")

    try:
        reponse = client.post(url_fhir, json=bundle, headers=ENTETES_FHIR)
    except httpx.TransportError as exc:
        raise ErreurPassagere(f"serveur FHIR injoignable : {exc}") from exc

    if reponse.is_success:
        return Resultat("route")
    if reponse.status_code >= 500 or reponse.status_code == 429:
        raise ErreurPassagere(f"serveur FHIR en erreur : HTTP {reponse.status_code}")
    # 4xx : le Bundle est refusé, le renvoyer à l'identique ne changera rien
    return Resultat("erreur", f"HTTP {reponse.status_code} : {_diagnostic(reponse)}")


def _diagnostic(reponse: httpx.Response) -> str:
    """Extrait le message d'erreur d'un OperationOutcome FHIR, ou le début du corps."""
    try:
        problemes = reponse.json().get("issue", [])
        texte = "; ".join(p.get("diagnostics", "") for p in problemes if p.get("diagnostics"))
    except ValueError:
        texte = ""
    return (texte or reponse.text)[:2000]


def traiter_un_lot(
    connexion: psycopg.Connection, client: httpx.Client, url_fhir: str, pseudonymiseur: Pseudonymiseur
) -> int:
    """Achemine un lot de messages dans une transaction ; renvoie le nombre de messages traités."""
    traites = 0
    with connexion.transaction():
        lignes = connexion.execute(SELECTION, (TAILLE_LOT,)).fetchall()
        for identifiant, evenement, controle, brut in lignes:
            try:
                resultat = acheminer(client, url_fhir, brut, pseudonymiseur)
            except ErreurPassagere:
                # Les messages déjà acheminés du lot sont validés ; celui-ci sera repris
                if traites == 0:
                    raise
                journal.warning("lot interrompu après %s messages : serveur FHIR indisponible", traites)
                break
            connexion.execute(MISE_A_JOUR, (resultat.statut, resultat.detail, identifiant))
            traites += 1
            if resultat.statut == "route":
                journal.debug("message %s ADT^%s ctrl=%s -> FHIR", identifiant, evenement, controle)
            else:
                journal.warning(
                    "message %s ADT^%s ctrl=%s en erreur : %s",
                    identifiant,
                    evenement,
                    controle,
                    resultat.detail,
                )
    return traites


def attendre_serveur_fhir(client: httpx.Client, url_fhir: str) -> None:
    """Patiente jusqu'à ce que le serveur FHIR réponde (il met une minute à démarrer)."""
    pause = PAUSE_S
    while True:
        try:
            if client.get(f"{url_fhir}/metadata", headers=ENTETES_FHIR).is_success:
                journal.info("serveur FHIR disponible : %s", url_fhir)
                return
        except httpx.TransportError:
            pass
        journal.info("serveur FHIR pas encore prêt, nouvel essai dans %.0f s", pause)
        time.sleep(pause)
        pause = min(pause * 2, PAUSE_MAX_S)


def principal() -> None:
    """Boucle de routage : traite les lots, et patiente quand la file est vide ou FHIR indisponible."""
    url_fhir = os.environ.get("FHIR_URL", "http://hapi:8080/fhir").rstrip("/")
    # Sans clé valide, le routeur refuse de démarrer plutôt que d'envoyer des données en clair
    pseudonymiseur = Pseudonymiseur.depuis_environnement()
    journal.info("pseudonymisation active (%r)", pseudonymiseur)
    with (
        httpx.Client(timeout=60) as client,
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as connexion,
    ):
        attendre_serveur_fhir(client, url_fhir)
        pause, cumul = PAUSE_S, 0
        while True:
            try:
                traites = traiter_un_lot(connexion, client, url_fhir, pseudonymiseur)
                pause = PAUSE_S
            except ErreurPassagere as exc:
                journal.warning("%s ; nouvel essai dans %.0f s", exc, pause)
                time.sleep(pause)
                pause = min(pause * 2, PAUSE_MAX_S)
                continue
            if traites:
                cumul += traites
                journal.info("%s messages acheminés vers FHIR (%s depuis le démarrage)", traites, cumul)
            else:
                time.sleep(PAUSE_S)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    # Une ligne par requête HTTP noierait le journal : seuls les avertissements de httpx sont gardés
    logging.getLogger("httpx").setLevel(logging.WARNING)
    principal()
