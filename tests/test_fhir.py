"""Tests de la conversion HL7 v2 ADT -> Bundle FHIR R4 et du routeur.

Les tests de correspondance champ à champ travaillent sur un mouvement non
pseudonymisé (fonction bundle_en_clair), pour vérifier chaque champ ; les tests
du routeur passent par la conversion réelle, toujours pseudonymisée.
"""

from dataclasses import replace
from datetime import datetime

import httpx
import pytest

from interop.fhir import BASE_SID, ErreurConversion, horodatage_fhir, lire_mouvement, vers_bundle
from interop.hl7v2 import Sejour, construire_adt
from interop.pseudonymisation import Pseudonymiseur
from interop.routeur import ErreurPassagere, acheminer

PSEUDO = Pseudonymiseur("cle-de-test-uniquement-0123456789abcdef")

SEJOUR = Sejour(
    ipp="10000003",
    nom="D'Arc & Fils",
    prenom="Jeanne",
    date_naissance="1990-01-06",
    sexe="F",
    adresse="3 rue Haute",
    ville="Boston",
    code_postal="02115",
    nda="2026000042",
    uf_code="2020",
    uf_libelle="Pneumologie",
    classe="I",
    type_admission="E",
    debut=datetime(2026, 7, 14, 9, 5),
    fin=datetime(2026, 7, 20, 16, 30),
    mode_sortie="20",
)


def bundle_en_clair(message: str) -> dict:
    """Bundle construit sans pseudonymisation, pour contrôler la correspondance des champs."""
    return vers_bundle(lire_mouvement(message))


def ressources(bundle: dict) -> dict:
    """Indexe les ressources d'un Bundle par type."""
    return {e["resource"]["resourceType"]: e for e in bundle["entry"]}


def test_a01_donne_un_bundle_transactionnel_conditionnel():
    """Un A01 produit Patient, Location et Encounter en PUT conditionnel sur l'identifiant."""
    bundle = bundle_en_clair(construire_adt(SEJOUR, "A01", id_controle="C1"))
    assert bundle["type"] == "transaction"
    entrees = ressources(bundle)
    assert set(entrees) == {"Patient", "Location", "Encounter"}
    assert entrees["Patient"]["request"] == {
        "method": "PUT",
        "url": f"Patient?identifier={BASE_SID}/ipp|10000003",
    }
    assert entrees["Encounter"]["request"]["url"] == f"Encounter?identifier={BASE_SID}/nda|2026000042"


def test_patient_est_correctement_mappe_et_desechappe():
    """Le nom contenant des délimiteurs HL7 échappés est restitué tel quel dans FHIR."""
    patient = ressources(bundle_en_clair(construire_adt(SEJOUR, "A01")))["Patient"]["resource"]
    assert patient["name"][0] == {"use": "official", "family": "D'Arc & Fils", "given": ["Jeanne"]}
    assert patient["gender"] == "female" and patient["birthDate"] == "1990-01-06"


def test_encounter_a01_en_cours_et_relie_au_patient():
    """L'admission crée un séjour en cours, rattaché au Patient et à l'UF du même Bundle."""
    entrees = ressources(bundle_en_clair(construire_adt(SEJOUR, "A01", id_controle="C1")))
    encounter = entrees["Encounter"]["resource"]
    assert encounter["status"] == "in-progress" and "end" not in encounter["period"]
    assert encounter["class"]["code"] == "IMP"
    assert encounter["subject"]["reference"] == entrees["Patient"]["fullUrl"]
    assert encounter["location"][0]["location"]["reference"] == entrees["Location"]["fullUrl"]
    assert encounter["meta"]["source"] == "urn:hl7v2:SIH_GAM:C1"


def test_encounter_a03_termine_avec_mode_de_sortie():
    """La sortie termine le séjour, avec date de fin et mode de sortie (ici décès)."""
    encounter = ressources(bundle_en_clair(construire_adt(SEJOUR, "A03")))["Encounter"]["resource"]
    assert encounter["status"] == "finished"
    assert encounter["period"]["end"] == "2026-07-20T16:30:00+02:00"
    assert encounter["hospitalization"]["dischargeDisposition"]["coding"][0]["code"] == "exp"


def test_horodatage_avec_fuseau_heure_hiver_et_ete():
    """L'heure locale de l'hôpital est convertie avec le bon décalage (hiver +01:00, été +02:00)."""
    assert horodatage_fhir("20260115083000") == "2026-01-15T08:30:00+01:00"
    assert horodatage_fhir("20260715083000") == "2026-07-15T08:30:00+02:00"


def test_code_sans_correspondance_refuse():
    """Un mode de sortie inconnu n'est pas inventé : la conversion échoue explicitement."""
    with pytest.raises(ErreurConversion, match="PV1-36"):
        bundle_en_clair(construire_adt(replace(SEJOUR, mode_sortie="99"), "A03"))


def client_simule(statut: int) -> httpx.Client:
    """Client HTTP dont le serveur FHIR simulé répond toujours avec le statut donné."""
    return httpx.Client(transport=httpx.MockTransport(lambda requete: httpx.Response(statut, json={})))


def test_routeur_succes_et_erreur_definitive():
    """2xx -> route ; 4xx -> erreur conservée avec son motif, sans bloquer la file."""
    message = construire_adt(SEJOUR, "A01")
    assert acheminer(client_simule(200), "http://fhir", message, PSEUDO).statut == "route"
    resultat = acheminer(client_simule(422), "http://fhir", message, PSEUDO)
    assert resultat.statut == "erreur" and "422" in resultat.detail


def test_routeur_erreur_passagere_a_reprendre():
    """5xx ou serveur injoignable : le message n'est pas marqué, il sera repris."""
    message = construire_adt(SEJOUR, "A01")
    with pytest.raises(ErreurPassagere):
        acheminer(client_simule(503), "http://fhir", message, PSEUDO)

    def panne(requete):
        """Simule un serveur FHIR arrêté."""
        raise httpx.ConnectError("refusé")

    with pytest.raises(ErreurPassagere):
        acheminer(httpx.Client(transport=httpx.MockTransport(panne)), "http://fhir", message, PSEUDO)


def test_routeur_message_inconvertible_en_erreur():
    """Un message dont la conversion échoue est placé en erreur, sans appel au serveur."""
    message = construire_adt(replace(SEJOUR, mode_sortie="99"), "A03")
    assert acheminer(client_simule(500), "http://fhir", message, PSEUDO).statut == "erreur"
