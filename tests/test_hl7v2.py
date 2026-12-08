"""Tests de construction, validation et acquittement des messages ADT."""

from datetime import datetime

import pytest

from interop.hl7v2 import (
    ErreurMessageInvalide,
    Sejour,
    construire_ack,
    construire_adt,
    echapper,
    lire_ack,
    lire_en_tete,
    valider,
)

SEJOUR = Sejour(
    ipp="10000001",
    nom="Martin",
    prenom="Lou",
    date_naissance="1980-05-17",
    sexe="F",
    adresse="12 rue des Lilas",
    ville="Boston",
    code_postal="02115",
    nda="S000001",
    uf_code="2010",
    uf_libelle="Cardiologie",
    classe="I",
    type_admission="E",
    debut=datetime(2026, 12, 1, 8, 30),
    fin=datetime(2026, 12, 4, 11, 0),
)


def test_echapper_les_delimiteurs():
    """Les cinq délimiteurs HL7 sont remplacés par leur séquence d'échappement."""
    assert echapper("A|B^C&D~E\\F") == "A\\F\\B\\S\\C\\T\\D\\R\\E\\E\\F"


def test_a01_valide_et_lisible():
    """Un A01 construit passe la validation et son en-tête est relu à l'identique."""
    message = construire_adt(SEJOUR, "A01", id_controle="CTRL1")
    en_tete = valider(message)
    assert (en_tete.type_message, en_tete.evenement, en_tete.id_controle) == ("ADT", "A01", "CTRL1")
    assert en_tete.horodatage_message == "20261201083000"


def test_a03_porte_la_date_et_le_mode_de_sortie():
    """Un A03 renseigne PV1-36 (mode de sortie) et PV1-45 (date de sortie)."""
    segments = construire_adt(SEJOUR, "A03").split("\r")
    pv1 = segments[3].split("|")
    assert pv1[36] == "01" and pv1[45] == "20261204110000"


def test_a03_sans_date_de_fin_refuse():
    """Impossible de construire une sortie pour un séjour sans date de fin."""
    sans_fin = Sejour(**{**SEJOUR.__dict__, "fin": None})
    with pytest.raises(ValueError):
        construire_adt(sans_fin, "A03")


def test_champ_obligatoire_absent_donne_ae():
    """Un champ clé manquant donne un AE qui nomme le champ."""
    message = construire_adt(SEJOUR, "A01").replace("S000001^^^HOPITAL_DEMO^VN", "")
    with pytest.raises(ErreurMessageInvalide) as exc:
        valider(message)
    assert exc.value.code_ack == "AE" and "PV1-19" in str(exc.value)


def test_type_non_pris_en_charge_donne_ar():
    """Un type de message hors périmètre est rejeté (AR, erreur 200)."""
    message = construire_adt(SEJOUR, "A01").replace("ADT^A01^ADT_A01", "ORU^R01^ORU_R01")
    with pytest.raises(ErreurMessageInvalide) as exc:
        valider(message)
    assert exc.value.code_ack == "AR" and exc.value.code_erreur == "200"


def test_ack_reference_le_message_recu():
    """L'ACK reprend en MSA-2 l'identifiant de contrôle du message acquitté."""
    en_tete = lire_en_tete(construire_adt(SEJOUR, "A01", id_controle="CTRL9"))
    ack = construire_ack(en_tete, "AA")
    assert lire_ack(ack) == ("AA", "CTRL9", "")
    assert "ERR" not in ack


def test_ack_erreur_contient_un_segment_err():
    """Un ACK d'erreur porte un segment ERR avec le code HL7 et le texte."""
    en_tete = lire_en_tete(construire_adt(SEJOUR, "A01", id_controle="CTRL9"))
    ack = construire_ack(en_tete, "AE", "champ absent", "101")
    assert ack.split("\r")[2].startswith("ERR|||101^champ absent")
