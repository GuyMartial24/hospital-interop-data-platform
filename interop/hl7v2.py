"""Construction, lecture et acquittement des messages HL7 v2.5 ADT.

Périmètre : ADT^A01 (admission) et ADT^A03 (sortie), structurés selon l'usage
courant du profil IHE PAM. La lecture s'appuie sur la bibliothèque python-hl7 ;
la construction et les ACK sont écrits ici pour rester explicites.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

import hl7

VERSION = "2.5"
ETABLISSEMENT = "HOPITAL_DEMO"
APPLICATION_EAI = "EAI_DEMO"
# HL7 v2 transmet l'heure locale de l'établissement, sans fuseau
FUSEAU = ZoneInfo("Europe/Paris")
EVENEMENTS_PRIS_EN_CHARGE = {"A01": "admission", "A03": "sortie"}

# Codes d'erreur HL7 (table 0357)
ERR_CHAMP_OBLIGATOIRE = "101"
ERR_TYPE_NON_PRIS_EN_CHARGE = "200"
ERR_VERSION = "203"
ERR_APPLICATION = "207"


# ---------------------------------------------------------------- construction


def echapper(valeur: object) -> str:
    """Échappe les caractères de délimitation HL7 dans une valeur de champ."""
    texte = "" if valeur is None else str(valeur)
    return (
        texte.replace("\\", "\\E\\")
        .replace("|", "\\F\\")
        .replace("^", "\\S\\")
        .replace("&", "\\T\\")
        .replace("~", "\\R\\")
        .replace("\r", " ")
        .replace("\n", " ")
    )


def maintenant_local() -> datetime:
    """Heure locale de l'hôpital, à la seconde, quel que soit le fuseau de la machine (UTC en conteneur)."""
    return datetime.now(FUSEAU).replace(tzinfo=None, microsecond=0)


def horodatage(dt: datetime) -> str:
    """Format HL7 TS : AAAAMMJJHHMMSS."""
    return dt.strftime("%Y%m%d%H%M%S")


@dataclass(frozen=True)
class Sejour:
    """Données nécessaires pour émettre les messages d'un séjour."""

    ipp: str  # identifiant permanent du patient
    nom: str
    prenom: str
    date_naissance: str  # AAAA-MM-JJ
    sexe: str  # M, F ou U
    adresse: str
    ville: str
    code_postal: str
    nda: str  # numéro de dossier administratif (le séjour)
    uf_code: str  # unité fonctionnelle d'hébergement
    uf_libelle: str
    classe: str  # I hospitalisation, E urgences
    type_admission: str  # table 0007 : E urgence, R programmée, L accouchement
    debut: datetime
    fin: datetime | None = None
    mode_sortie: str = "01"  # table 0112 : 01 domicile, 02 transfert, 20 décès


def construire_adt(sejour: Sejour, evenement: str, id_controle: str | None = None) -> str:
    """Construit un ADT^A01 ou ADT^A03 ; les segments sont séparés par CR."""
    if evenement not in EVENEMENTS_PRIS_EN_CHARGE:
        raise ValueError(f"événement non pris en charge : {evenement}")
    if evenement == "A03" and sejour.fin is None:
        raise ValueError("une sortie (A03) exige une date de fin")

    quand = sejour.debut if evenement == "A01" else sejour.fin
    controle = id_controle or uuid.uuid4().hex[:20].upper()
    e = echapper
    msh = (
        f"MSH|^~\\&|SIH_GAM|{ETABLISSEMENT}|{APPLICATION_EAI}|{ETABLISSEMENT}|"
        f"{horodatage(quand)}||ADT^{evenement}^ADT_{evenement}|{controle}|P|{VERSION}"
        f"|||AL|NE|FRA|UNICODE UTF-8|FR"
    )
    evn = f"EVN||{horodatage(quand)}||||{horodatage(quand)}"
    pid = (
        f"PID|1||{e(sejour.ipp)}^^^{ETABLISSEMENT}^PI||{e(sejour.nom)}^{e(sejour.prenom)}^^^^^L"
        f"||{sejour.date_naissance.replace('-', '')}|{e(sejour.sexe)}|||"
        f"{e(sejour.adresse)}^^{e(sejour.ville)}^^{e(sejour.code_postal)}^USA^H"
    )
    champs_pv1 = [""] * 46
    champs_pv1[1] = "1"
    champs_pv1[2] = sejour.classe
    champs_pv1[3] = f"{e(sejour.uf_code)}^^^{ETABLISSEMENT}^^^^^{e(sejour.uf_libelle)}"
    champs_pv1[4] = sejour.type_admission
    champs_pv1[10] = e(sejour.uf_code)
    champs_pv1[19] = f"{e(sejour.nda)}^^^{ETABLISSEMENT}^VN"
    champs_pv1[44] = horodatage(sejour.debut)
    if evenement == "A03":
        champs_pv1[36] = sejour.mode_sortie
        champs_pv1[45] = horodatage(sejour.fin)
    pv1 = "PV1" + "|".join(champs_pv1)
    return "\r".join([msh, evn, pid, pv1])


# --------------------------------------------------------------------- lecture


class ErreurMessageInvalide(Exception):
    """Message lisible mais non conforme ; porte le code d'erreur HL7 et le code ACK."""

    def __init__(self, texte: str, code_erreur: str, code_ack: str = "AE"):
        """Mémorise le code d'erreur HL7 (table 0357) et le code ACK à renvoyer (AE ou AR)."""
        super().__init__(texte)
        self.code_erreur = code_erreur
        self.code_ack = code_ack


@dataclass(frozen=True)
class EnTete:
    """Champs d'en-tête utiles au routage, à la traçabilité et à l'ACK."""

    id_controle: str
    application_emettrice: str
    etablissement_emetteur: str
    type_message: str  # ADT
    evenement: str  # A01
    version: str
    horodatage_message: str


def lire_champ(message: hl7.Message, chemin: str) -> str:
    """Lit un champ par son chemin python-hl7 (ex. « PID.F3.R1.C1 »), déséchappé ; vide s'il est absent."""
    try:
        return message.unescape(str(message[chemin]).strip())
    except (KeyError, IndexError):
        return ""


def lire_en_tete(brut: str) -> EnTete:
    """Lit l'en-tête MSH ; lève ValueError si le message n'est pas du HL7."""
    if not brut.startswith("MSH"):
        raise ValueError("le message ne commence pas par un segment MSH")
    message = hl7.parse(brut)
    return EnTete(
        id_controle=lire_champ(message, "MSH.F10"),
        application_emettrice=lire_champ(message, "MSH.F3"),
        etablissement_emetteur=lire_champ(message, "MSH.F4"),
        type_message=lire_champ(message, "MSH.F9.R1.C1"),
        evenement=lire_champ(message, "MSH.F9.R1.C2"),
        version=lire_champ(message, "MSH.F12"),
        horodatage_message=lire_champ(message, "MSH.F7"),
    )


def valider(brut: str) -> EnTete:
    """Contrôles d'acceptation avant persistance : structure, type et champs clés.

    AR (rejet) : le message n'a pas sa place ici, le renvoyer ne servira à rien.
    AE (erreur) : le message est attendu mais incomplet, l'émetteur doit le corriger.
    """
    en_tete = lire_en_tete(brut)
    if not en_tete.id_controle:
        raise ErreurMessageInvalide("MSH-10 (identifiant de contrôle) absent", ERR_CHAMP_OBLIGATOIRE)
    if not en_tete.version.startswith("2."):
        raise ErreurMessageInvalide(f"version {en_tete.version!r} non prise en charge", ERR_VERSION, "AR")
    if en_tete.type_message != "ADT" or en_tete.evenement not in EVENEMENTS_PRIS_EN_CHARGE:
        raise ErreurMessageInvalide(
            f"type {en_tete.type_message}^{en_tete.evenement} non pris en charge",
            ERR_TYPE_NON_PRIS_EN_CHARGE,
            "AR",
        )
    message = hl7.parse(brut)
    obligatoires = {
        "PID-3 (IPP)": "PID.F3.R1.C1",
        "PV1-2 (classe de patient)": "PV1.F2",
        "PV1-3 (unité d'hébergement)": "PV1.F3.R1.C1",
        "PV1-19 (numéro de séjour)": "PV1.F19.R1.C1",
        "PV1-44 (date d'admission)": "PV1.F44",
    }
    if en_tete.evenement == "A03":
        obligatoires["PV1-45 (date de sortie)"] = "PV1.F45"
    manquants = [nom for nom, chemin in obligatoires.items() if not lire_champ(message, chemin)]
    if manquants:
        raise ErreurMessageInvalide("champ(s) absent(s) : " + ", ".join(manquants), ERR_CHAMP_OBLIGATOIRE)
    return en_tete


# ------------------------------------------------------------------------- ACK


def construire_ack(
    en_tete: EnTete | None,
    code: str,
    texte: str = "",
    code_erreur: str | None = None,
    maintenant: datetime | None = None,
) -> str:
    """Construit l'acquittement HL7 (mode original) : MSA, et ERR en cas d'erreur.

    en_tete vaut None quand le message reçu est illisible : l'ACK est alors
    émis sans référence au message d'origine.
    """
    maintenant = maintenant or maintenant_local()
    evenement = en_tete.evenement if en_tete else ""
    msh = (
        f"MSH|^~\\&|{APPLICATION_EAI}|{ETABLISSEMENT}|"
        f"{en_tete.application_emettrice if en_tete else ''}|"
        f"{en_tete.etablissement_emetteur if en_tete else ''}|"
        f"{horodatage(maintenant)}||ACK^{evenement}^ACK|{uuid.uuid4().hex[:20].upper()}|P|{VERSION}"
    )
    msa = f"MSA|{code}|{en_tete.id_controle if en_tete else ''}|{echapper(texte)}"
    segments = [msh, msa]
    if code != "AA":
        segments.append(f"ERR|||{code_erreur or ERR_APPLICATION}^{echapper(texte)}^HL70357|E")
    return "\r".join(segments)


def lire_ack(brut: str) -> tuple[str, str, str]:
    """Retourne (code MSA-1, identifiant acquitté MSA-2, texte MSA-3)."""
    message = hl7.parse(brut)
    return lire_champ(message, "MSA.F1"), lire_champ(message, "MSA.F2"), lire_champ(message, "MSA.F3")
