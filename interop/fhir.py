"""Conversion des messages HL7 v2 ADT en ressources FHIR R4.

Un message ADT devient un Bundle FHIR de type « transaction » contenant trois
ressources, chacune écrite en « mise à jour conditionnelle » sur son identifiant
métier (PUT Patient?identifier=...) :

    Patient    identifié par l'IPP          (PID-3)
    Location   l'unité fonctionnelle (UF)   (PV1-3)
    Encounter  le séjour, identifié par le numéro de dossier (PV1-19)

La mise à jour conditionnelle rend l'envoi idempotent : rejouer un message
réécrit les mêmes ressources au lieu d'en créer de nouvelles. L'A01 crée le
séjour « in-progress », l'A03 le passe à « finished » avec sa date de sortie.

Le message est pseudonymisé avant conversion (interop/pseudonymisation.py) : aucune
donnée identifiante n'est envoyée au serveur FHIR.

Table de correspondance détaillée : docs/mapping_hl7v2_fhir.md
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

import hl7

from interop.hl7v2 import FUSEAU, lire_champ, valider

if TYPE_CHECKING:  # import réservé au typage, pour éviter un import circulaire
    from interop.pseudonymisation import Pseudonymiseur

# Systèmes d'identifiants de l'hôpital fictif (en production : OID de l'établissement)
BASE_SID = "https://hopital-demo.example/fhir/sid"
SID_UF = f"{BASE_SID}/uf"

# Terminologies HL7 publiées pour FHIR
CS_ACT_CODE = "http://terminology.hl7.org/CodeSystem/v3-ActCode"
CS_V2_0007 = "http://terminology.hl7.org/CodeSystem/v2-0007"  # type d'admission
CS_SORTIE = "http://terminology.hl7.org/CodeSystem/discharge-disposition"
CS_V2_0203 = "http://terminology.hl7.org/CodeSystem/v2-0203"  # type d'identifiant
CS_V3_OBSERVATION_VALUE = (
    "http://terminology.hl7.org/CodeSystem/v3-ObservationValue"  # étiquettes de sécurité
)

ESPACE_UUID = uuid.UUID("6f1d3c52-8a0e-4b8e-9a51-1d2f0c7e9b10")

# Correspondances HL7 v2 -> FHIR
SEXES = {"M": "male", "F": "female", "O": "other", "U": "unknown", "A": "other", "N": "unknown"}
CLASSES = {"I": ("IMP", "inpatient encounter"), "E": ("EMER", "emergency")}
TYPES_ADMISSION = {"E": "Emergency", "R": "Routine", "L": "Labor and Delivery", "U": "Urgent"}
MODES_SORTIE = {
    "01": ("home", "Home"),
    "02": ("other-hcf", "Other healthcare facility"),
    "20": ("exp", "Expired"),
}


class ErreurConversion(Exception):
    """Message valide en HL7 mais impossible à convertir (valeur hors table, date invalide...)."""


@dataclass(frozen=True)
class MouvementADT:
    """Contenu métier d'un message ADT, indépendant de la syntaxe HL7."""

    evenement: str
    id_controle: str
    application_emettrice: str
    ipp: str
    nom: str
    prenom: str
    date_naissance: str  # AAAAMMJJ
    sexe: str
    adresse: str
    ville: str
    code_postal: str
    pays: str
    nda: str
    classe: str
    uf_code: str
    uf_libelle: str
    type_admission: str
    debut: str  # horodatage HL7
    fin: str
    mode_sortie: str
    pseudonymise: bool = False
    version_pseudonymisation: str = ""


# ---------------------------------------------------------------- lecture HL7


def lire_mouvement(brut: str) -> MouvementADT:
    """Valide le message ADT puis en extrait les champs utiles à FHIR."""
    en_tete = valider(brut)
    m = hl7.parse(brut)
    return MouvementADT(
        evenement=en_tete.evenement,
        id_controle=en_tete.id_controle,
        application_emettrice=en_tete.application_emettrice,
        ipp=lire_champ(m, "PID.F3.R1.C1"),
        nom=lire_champ(m, "PID.F5.R1.C1"),
        prenom=lire_champ(m, "PID.F5.R1.C2"),
        date_naissance=lire_champ(m, "PID.F7"),
        sexe=lire_champ(m, "PID.F8"),
        adresse=lire_champ(m, "PID.F11.R1.C1"),
        ville=lire_champ(m, "PID.F11.R1.C3"),
        code_postal=lire_champ(m, "PID.F11.R1.C5"),
        pays=lire_champ(m, "PID.F11.R1.C6"),
        nda=lire_champ(m, "PV1.F19.R1.C1"),
        classe=lire_champ(m, "PV1.F2"),
        uf_code=lire_champ(m, "PV1.F3.R1.C1"),
        uf_libelle=lire_champ(m, "PV1.F3.R1.C9"),
        type_admission=lire_champ(m, "PV1.F4"),
        debut=lire_champ(m, "PV1.F44"),
        fin=lire_champ(m, "PV1.F45"),
        mode_sortie=lire_champ(m, "PV1.F36"),
    )


# ------------------------------------------------------------ conversions


def date_fhir(valeur: str) -> str:
    """Convertit une date HL7 (AAAAMMJJ, ou AAAAMM une fois pseudonymisée) en date FHIR."""
    try:
        if len(valeur) == 6:  # date partielle, autorisée par FHIR : AAAA-MM
            return datetime.strptime(valeur, "%Y%m").strftime("%Y-%m")
        return datetime.strptime(valeur[:8], "%Y%m%d").date().isoformat()
    except ValueError as exc:
        raise ErreurConversion(f"date invalide : {valeur!r}") from exc


def horodatage_fhir(valeur: str) -> str:
    """Convertit un horodatage HL7 (heure locale de l'hôpital) en dateTime FHIR avec fuseau."""
    try:
        local = datetime.strptime(valeur[:14], "%Y%m%d%H%M%S").replace(tzinfo=FUSEAU)
    except ValueError as exc:
        raise ErreurConversion(f"horodatage invalide : {valeur!r}") from exc
    return local.isoformat()


def coder(table: dict, code: str, nom_champ: str):
    """Traduit un code HL7 via une table de correspondance ; refuse un code inconnu."""
    if code not in table:
        raise ErreurConversion(f"{nom_champ} : code {code!r} sans correspondance FHIR")
    return table[code]


def urn(*parties: str) -> str:
    """Identifiant temporaire et stable d'une ressource dans le Bundle (urn:uuid)."""
    return f"urn:uuid:{uuid.uuid5(ESPACE_UUID, '|'.join(parties))}"


def systeme(mvt: MouvementADT, nature: str) -> str:
    """Système d'identifiant : celui de l'hôpital, ou celui des pseudonymes (avec version de clé)."""
    if mvt.pseudonymise:
        return f"{BASE_SID}/{nature}-pseudo/{mvt.version_pseudonymisation}"
    return f"{BASE_SID}/{nature}"


def meta_securite(mvt: MouvementADT) -> dict:
    """Étiquette FHIR « PSEUDED » signalant une ressource pseudonymisée ; vide sinon."""
    if not mvt.pseudonymise:
        return {}
    return {"security": [{"system": CS_V3_OBSERVATION_VALUE, "code": "PSEUDED", "display": "pseudonymized"}]}


# ----------------------------------------------------------- ressources FHIR


def patient(mvt: MouvementADT) -> dict:
    """Ressource Patient : identifiant (pseudonyme), sexe, date et lieu de naissance généralisés."""
    identifiant = {"use": "usual", "system": systeme(mvt, "ipp"), "value": mvt.ipp}
    if not mvt.pseudonymise:
        identifiant["type"] = {"coding": [{"system": CS_V2_0203, "code": "PI"}]}
    ressource = {"resourceType": "Patient", "identifier": [identifiant]}
    if meta_securite(mvt):
        ressource["meta"] = meta_securite(mvt)
    # Les éléments identifiants ne sont écrits que s'ils sont présents (absents une fois pseudonymisés)
    if mvt.nom or mvt.prenom:
        nom = {"use": "official", "family": mvt.nom}
        if mvt.prenom:
            nom["given"] = [mvt.prenom]
        ressource["name"] = [nom]
    ressource["gender"] = coder(SEXES, mvt.sexe or "U", "PID-8 (sexe)")
    ressource["birthDate"] = date_fhir(mvt.date_naissance)
    adresse = {
        "use": "home",
        "line": [mvt.adresse] if mvt.adresse else None,
        "city": mvt.ville or None,
        "postalCode": mvt.code_postal or None,
        "country": mvt.pays or None,
    }
    if any(v for k, v in adresse.items() if k != "use"):
        ressource["address"] = [{k: v for k, v in adresse.items() if v}]
    return ressource


def location(mvt: MouvementADT) -> dict:
    """Ressource Location : l'unité fonctionnelle d'hébergement."""
    return {
        "resourceType": "Location",
        "identifier": [{"system": SID_UF, "value": mvt.uf_code}],
        "status": "active",
        "name": mvt.uf_libelle or mvt.uf_code,
        "mode": "instance",
        "physicalType": {
            "coding": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/location-physical-type",
                    "code": "wa",
                    "display": "Ward",
                }
            ]
        },
    }


def encounter(mvt: MouvementADT, ref_patient: str, ref_location: str) -> dict:
    """Ressource Encounter : le séjour, en cours (A01) ou terminé (A03)."""
    sortie = mvt.evenement == "A03"
    code_classe, libelle_classe = coder(CLASSES, mvt.classe, "PV1-2 (classe de patient)")
    periode = {"start": horodatage_fhir(mvt.debut)}
    if sortie:
        periode["end"] = horodatage_fhir(mvt.fin)
    ressource = {
        "resourceType": "Encounter",
        # Lien de traçabilité vers le message source conservé en bronze
        "meta": {"source": f"urn:hl7v2:{mvt.application_emettrice}:{mvt.id_controle}", **meta_securite(mvt)},
        "identifier": [{"use": "official", "system": systeme(mvt, "nda"), "value": mvt.nda}],
        "status": "finished" if sortie else "in-progress",
        "class": {"system": CS_ACT_CODE, "code": code_classe, "display": libelle_classe},
        "type": [
            {
                "coding": [
                    {
                        "system": CS_V2_0007,
                        "code": mvt.type_admission,
                        "display": coder(TYPES_ADMISSION, mvt.type_admission, "PV1-4 (type d'admission)"),
                    }
                ]
            }
        ],
        "subject": {"reference": ref_patient},
        "period": periode,
        "location": [
            {"location": {"reference": ref_location}, "status": "completed" if sortie else "active"}
        ],
    }
    if sortie:
        code, libelle = coder(MODES_SORTIE, mvt.mode_sortie or "01", "PV1-36 (mode de sortie)")
        ressource["hospitalization"] = {
            "dischargeDisposition": {"coding": [{"system": CS_SORTIE, "code": code, "display": libelle}]}
        }
    return ressource


def _entree(ref: str, ressource: dict, systeme: str, valeur: str) -> dict:
    """Entrée de Bundle en mise à jour conditionnelle sur l'identifiant métier."""
    return {
        "fullUrl": ref,
        "resource": ressource,
        "request": {"method": "PUT", "url": f"{ressource['resourceType']}?identifier={systeme}|{valeur}"},
    }


def vers_bundle(mvt: MouvementADT) -> dict:
    """Assemble le Bundle transactionnel (Patient, Location, Encounter) d'un mouvement."""
    ref_patient = urn("Patient", mvt.ipp)
    ref_location = urn("Location", mvt.uf_code)
    return {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": [
            _entree(ref_patient, patient(mvt), systeme(mvt, "ipp"), mvt.ipp),
            _entree(ref_location, location(mvt), SID_UF, mvt.uf_code),
            _entree(
                urn("Encounter", mvt.nda),
                encounter(mvt, ref_patient, ref_location),
                systeme(mvt, "nda"),
                mvt.nda,
            ),
        ],
    }


def convertir(brut: str, pseudonymiseur: Pseudonymiseur) -> dict:
    """Message HL7 v2 brut -> Bundle FHIR R4 transactionnel, pseudonymisé.

    Le pseudonymiseur est obligatoire : il n'existe pas de chemin qui enverrait
    des données identifiantes au serveur FHIR.
    """
    return vers_bundle(pseudonymiseur.appliquer(lire_mouvement(brut)))
