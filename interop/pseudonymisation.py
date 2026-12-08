"""Pseudonymisation des mouvements ADT avant leur sortie de la zone d'interopérabilité.

Principe : les données identifiantes s'arrêtent à la couche bronze (accès restreint).
Tout ce qui part vers FHIR, puis vers l'entrepôt, est pseudonymisé ainsi :

    IPP, numéro de séjour  -> HMAC-SHA256 avec une clé secrète (pseudonyme stable)
    nom, prénom, adresse   -> supprimés
    date de naissance      -> réduite à l'année et au mois (suffit pour l'âge et OMOP)
    code postal            -> réduit aux 3 premiers caractères (zone géographique)
    sexe, dates du séjour, UF, modes d'entrée et de sortie -> conservés (utiles au pilotage)

Pourquoi un HMAC et pas un simple hachage : sans la clé, on ne peut pas recalculer
le pseudonyme d'un IPP connu (un IPP a peu de valeurs possibles, un hachage simple
se retrouverait par essai exhaustif). Le même IPP donne toujours le même pseudonyme,
ce qui permet de suivre un patient d'un séjour à l'autre sans connaître son identité.

Il s'agit d'une pseudonymisation au sens du RGPD, pas d'une anonymisation : le
détenteur de la clé et de la couche bronze peut ré-identifier, et les données
restent des données de santé à caractère personnel. Détails : docs/pseudonymisation.md
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import replace

from interop.fhir import MouvementADT

TAILLE_MIN_CLE = 32  # octets : la clé doit être au moins aussi longue que la sortie de SHA-256
LONGUEUR_PSEUDONYME = 32  # caractères hexadécimaux, soit 128 bits : collision négligeable


class ErreurCle(Exception):
    """Clé de pseudonymisation absente ou trop faible : le service refuse de démarrer."""


class Pseudonymiseur:
    """Calcule des pseudonymes HMAC-SHA256 et retire les données identifiantes."""

    def __init__(self, cle: str, version: str = "v1"):
        """Vérifie la clé ; la version est portée par les pseudonymes, pour permettre une rotation."""
        if not cle or len(cle.encode("utf-8")) < TAILLE_MIN_CLE:
            raise ErreurCle(f"clé de pseudonymisation absente ou de moins de {TAILLE_MIN_CLE} octets")
        self._cle = cle.encode("utf-8")
        self.version = version

    @classmethod
    def depuis_environnement(cls) -> Pseudonymiseur:
        """Lit la clé dans PSEUDO_CLE (fichier .env, jamais dans le code) et sa version (PSEUDO_VERSION)."""
        return cls(os.environ.get("PSEUDO_CLE", ""), os.environ.get("PSEUDO_VERSION", "v1"))

    def __repr__(self) -> str:
        """Représentation sans la clé, pour qu'elle n'apparaisse jamais dans un journal."""
        return f"Pseudonymiseur(version={self.version!r})"

    def pseudonyme(self, domaine: str, valeur: str) -> str:
        """Pseudonyme stable ; le domaine (ipp, nda) évite qu'un IPP et un NDA égaux coïncident."""
        empreinte = hmac.new(self._cle, f"{domaine}:{valeur}".encode(), hashlib.sha256)
        return empreinte.hexdigest()[:LONGUEUR_PSEUDONYME]

    def appliquer(self, mvt: MouvementADT) -> MouvementADT:
        """Renvoie le mouvement pseudonymisé, prêt à quitter la zone d'interopérabilité."""
        return replace(
            mvt,
            ipp=self.pseudonyme("ipp", mvt.ipp),
            nda=self.pseudonyme("nda", mvt.nda),
            nom="",
            prenom="",
            adresse="",
            ville="",
            date_naissance=mvt.date_naissance[:6],  # AAAAMM
            code_postal=mvt.code_postal[:3],
            pseudonymise=True,
            version_pseudonymisation=self.version,
        )
