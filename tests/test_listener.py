"""Tests du récepteur MLLP de bout en bout sur un vrai socket, avec un dépôt en mémoire."""

import asyncio
from datetime import datetime

import pytest

from interop import mllp
from interop.hl7v2 import Sejour, construire_adt, lire_ack
from interop.listener import Reception, gerer_connexion

SEJOUR = Sejour(
    ipp="10000002",
    nom="Bernard",
    prenom="Sam",
    date_naissance="1955-02-03",
    sexe="M",
    adresse="1 place du Marché",
    ville="Boston",
    code_postal="02115",
    nda="S000002",
    uf_code="1010",
    uf_libelle="Urgences",
    classe="E",
    type_admission="E",
    debut=datetime(2026, 12, 2, 22, 15),
)


class DepotMemoire:
    """Dépôt de test reproduisant la règle d'idempotence de bronze.hl7_messages."""

    def __init__(self, en_panne: bool = False):
        """Démarre vide ; en_panne simule une base indisponible."""
        self.receptions: list[Reception] = []
        self.en_panne = en_panne

    async def enregistrer(self, reception: Reception) -> int | None:
        """Ajoute la réception, sauf doublon d'un message déjà accepté."""
        if self.en_panne:
            raise ConnectionError("base indisponible")
        if reception.code_ack == "AA" and any(
            r.code_ack == "AA" and r.en_tete.id_controle == reception.en_tete.id_controle
            for r in self.receptions
        ):
            return None
        self.receptions.append(reception)
        return len(self.receptions)


async def envoyer(depot, *messages: bytes) -> list[str]:
    """Démarre un récepteur éphémère, envoie les trames et renvoie les ACK lus."""
    serveur = await asyncio.start_server(lambda r, w: gerer_connexion(r, w, depot), "127.0.0.1", 0)
    port = serveur.sockets[0].getsockname()[1]
    async with serveur:
        lecteur, ecrivain = await asyncio.open_connection("127.0.0.1", port)
        acks = []
        for trame in messages:
            ecrivain.write(trame)
            await ecrivain.drain()
            acks.append(await asyncio.wait_for(mllp.lire_message(lecteur), timeout=5))
        ecrivain.close()
        await ecrivain.wait_closed()
    return acks


def test_encadrement_aller_retour():
    """Encadrer puis désencadrer rend le message d'origine ; une trame nue est refusée."""
    assert mllp.desencadrer(mllp.encadrer("MSH|x")) == "MSH|x"
    with pytest.raises(mllp.ErreurMLLP):
        mllp.desencadrer(b"MSH|x")


async def test_message_valide_acquitte_aa_et_enregistre():
    """Un message valide est enregistré puis acquitté AA."""
    depot = DepotMemoire()
    [ack] = await envoyer(depot, mllp.encadrer(construire_adt(SEJOUR, "A01", id_controle="C1")))
    assert lire_ack(ack)[:2] == ("AA", "C1")
    assert len(depot.receptions) == 1


async def test_plusieurs_messages_sur_une_connexion_et_doublon():
    """Un renvoi du même message est acquitté AA mais enregistré une seule fois."""
    depot = DepotMemoire()
    trame = mllp.encadrer(construire_adt(SEJOUR, "A01", id_controle="C2"))
    acks = await envoyer(depot, trame, trame)
    # Le renvoi est acquitté AA (l'émetteur doit pouvoir avancer) mais pas réenregistré
    assert [lire_ack(a)[0] for a in acks] == ["AA", "AA"]
    assert len(depot.receptions) == 1


async def test_message_rejete_est_trace():
    """Un contenu illisible est rejeté (AR) mais conservé pour analyse."""
    depot = DepotMemoire()
    trame = mllp.encadrer("ceci n'est pas du HL7")
    [ack] = await envoyer(depot, trame)
    assert lire_ack(ack)[0] == "AR"
    assert depot.receptions[0].code_ack == "AR"


async def test_base_indisponible_donne_ae_pour_renvoi():
    """Si la base est indisponible, l'AE invite l'émetteur à renvoyer."""
    [ack] = await envoyer(DepotMemoire(en_panne=True), mllp.encadrer(construire_adt(SEJOUR, "A01")))
    assert lire_ack(ack)[0] == "AE"


async def test_octets_parasites_avant_le_message_ignores():
    """Les octets reçus avant le début de trame MLLP sont ignorés."""
    depot = DepotMemoire()
    trame = b"\r\n" + mllp.encadrer(construire_adt(SEJOUR, "A01", id_controle="C3"))
    [ack] = await envoyer(depot, trame)
    assert lire_ack(ack)[0] == "AA"
