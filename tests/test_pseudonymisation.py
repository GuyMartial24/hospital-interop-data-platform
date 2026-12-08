"""Tests de la pseudonymisation : pseudonymes HMAC, suppression des données identifiantes."""

import json
from datetime import datetime

import pytest

from interop.fhir import convertir
from interop.hl7v2 import Sejour, construire_adt
from interop.pseudonymisation import ErreurCle, Pseudonymiseur

CLE = "cle-de-test-uniquement-0123456789abcdef"
SEJOUR = Sejour(
    ipp="10000004",
    nom="Lefebvre",
    prenom="Camille",
    date_naissance="1972-09-23",
    sexe="F",
    adresse="8 avenue des Tilleuls",
    ville="Worcester",
    code_postal="01602",
    nda="2026000099",
    uf_code="2010",
    uf_libelle="Cardiologie",
    classe="I",
    type_admission="E",
    debut=datetime(2026, 3, 2, 10, 0),
    fin=datetime(2026, 3, 5, 9, 0),
)


def bundle(sejour: Sejour = SEJOUR, evenement: str = "A03", cle: str = CLE) -> dict:
    """Bundle FHIR pseudonymisé d'un séjour."""
    return convertir(construire_adt(sejour, evenement), Pseudonymiseur(cle))


def ressource(b: dict, type_ressource: str) -> dict:
    """Extrait du Bundle la ressource du type demandé."""
    return next(e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == type_ressource)


def test_aucune_donnee_identifiante_dans_le_bundle():
    """Ni nom, ni prénom, ni adresse, ni IPP, ni NDA, ni date de naissance complète ne sortent."""
    texte = json.dumps(bundle(), ensure_ascii=False)
    for valeur in ("Lefebvre", "Camille", "Tilleuls", "Worcester", "10000004", "2026000099", "1972-09-23"):
        assert valeur not in texte, valeur


def test_donnees_utiles_au_pilotage_conservees():
    """Sexe, mois de naissance, zone postale, dates du séjour et UF restent disponibles."""
    b = bundle()
    patient, sejour = ressource(b, "Patient"), ressource(b, "Encounter")
    assert patient["gender"] == "female" and patient["birthDate"] == "1972-09"
    assert patient["address"] == [{"use": "home", "postalCode": "016", "country": "USA"}]
    assert sejour["period"]["start"].startswith("2026-03-02T10:00")
    assert ressource(b, "Location")["identifier"][0]["value"] == "2010"


def test_pseudonyme_stable_pour_suivre_un_patient():
    """Le même IPP donne le même pseudonyme d'un message à l'autre (A01 puis A03)."""
    ipp_a01 = ressource(bundle(evenement="A01"), "Patient")["identifier"][0]["value"]
    ipp_a03 = ressource(bundle(evenement="A03"), "Patient")["identifier"][0]["value"]
    assert ipp_a01 == ipp_a03 and len(ipp_a01) == 32


def test_pseudonyme_depend_de_la_cle_et_du_domaine():
    """Une autre clé donne un autre pseudonyme ; un IPP et un NDA de même valeur ne coïncident pas."""
    autre = ressource(bundle(cle=CLE + "-autre"), "Patient")["identifier"][0]["value"]
    assert autre != ressource(bundle(), "Patient")["identifier"][0]["value"]
    p = Pseudonymiseur(CLE)
    assert p.pseudonyme("ipp", "123") != p.pseudonyme("nda", "123")


def test_ressources_etiquetees_et_systeme_versionne():
    """Patient et Encounter portent l'étiquette PSEUDED et un système d'identifiant versionné."""
    b = bundle()
    for type_ressource in ("Patient", "Encounter"):
        r = ressource(b, type_ressource)
        assert r["meta"]["security"][0]["code"] == "PSEUDED"
        assert r["identifier"][0]["system"].endswith("-pseudo/v1")


@pytest.mark.parametrize("cle", ["", "trop-courte"])
def test_cle_absente_ou_faible_refusee(cle):
    """Une clé vide ou de moins de 32 octets empêche le démarrage."""
    with pytest.raises(ErreurCle):
        Pseudonymiseur(cle)


def test_la_cle_n_apparait_pas_dans_les_journaux():
    """La représentation de l'objet, utilisée dans les journaux, ne contient pas la clé."""
    assert CLE not in repr(Pseudonymiseur(CLE))
