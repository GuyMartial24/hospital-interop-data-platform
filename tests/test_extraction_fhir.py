"""Tests de l'extraction incrémentale FHIR : pagination par curseur et préparation des lignes."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from interop import extraction_fhir
from interop.extraction_fhir import ErreurPagination, extraire_type, ligne


def ressource(numero: int, maj: str) -> dict:
    """Ressource Encounter minimale avec sa date de mise à jour."""
    return {"resourceType": "Encounter", "id": str(numero), "meta": {"versionId": "2", "lastUpdated": maj}}


class ConnexionSimulee:
    """Connexion PostgreSQL factice : renvoie une date de dernière extraction et mémorise les écritures."""

    def __init__(self, derniere: datetime | None):
        """Mémorise la date de dernière extraction à renvoyer."""
        self.derniere = derniere
        self.ecrites: list[tuple] = []

    def execute(self, requete, parametres=None):
        """Simule la lecture de max(maj_le)."""
        return self

    def fetchone(self):
        """Renvoie la date de dernière extraction."""
        return (self.derniere,)

    def cursor(self):
        """Fournit un curseur qui enregistre les lignes insérées."""
        return self

    def __enter__(self):
        """Contexte du curseur."""
        return self

    def __exit__(self, *exc):
        """Fin du contexte du curseur."""
        return False

    def executemany(self, requete, lignes):
        """Mémorise les lignes insérées."""
        self.ecrites.extend(lignes)


def serveur(pages: list[list[dict]], requetes: list[httpx.Request]) -> httpx.Client:
    """Client HTTP dont le serveur FHIR simulé renvoie les pages successivement."""

    def repondre(requete: httpx.Request) -> httpx.Response:
        """Renvoie la page suivante et garde la requête pour inspection."""
        requetes.append(requete)
        entrees = [{"resource": r} for r in pages[len(requetes) - 1]]
        return httpx.Response(200, json={"resourceType": "Bundle", "entry": entrees})

    return httpx.Client(transport=httpx.MockTransport(repondre))


def test_ligne_prepare_version_date_et_json():
    """Une ressource devient (type, id, version, date, JSON)."""
    type_r, ident, version, maj, contenu = ligne(ressource(7, "2026-12-01T10:00:00.000+00:00"))
    assert (type_r, ident, version, maj) == ("Encounter", "7", 2, "2026-12-01T10:00:00.000+00:00")
    assert json.loads(contenu)["id"] == "7"


def test_pagination_par_curseur(monkeypatch):
    """Une page pleine relance une requête à partir de la dernière date lue ; une page partielle termine."""
    monkeypatch.setattr(extraction_fhir, "TAILLE_PAGE", 2)
    pages = [
        [ressource(1, "2026-12-01T10:00:00Z"), ressource(2, "2026-12-01T11:00:00Z")],
        [ressource(2, "2026-12-01T11:00:00Z"), ressource(3, "2026-12-01T12:00:00Z")],
        [ressource(3, "2026-12-01T12:00:00Z")],
    ]
    requetes: list[httpx.Request] = []
    connexion = ConnexionSimulee(datetime(2026, 11, 30, tzinfo=UTC))
    total = extraire_type(connexion, serveur(pages, requetes), "http://fhir", "Encounter")
    assert total == 5 and len(requetes) == 3
    assert requetes[0].url.params["_lastUpdated"] == "ge2026-11-30T00:00:00+00:00"
    assert requetes[1].url.params["_lastUpdated"] == "ge2026-12-01T11:00:00Z"


def test_premiere_extraction_sans_filtre_de_date(monkeypatch):
    """Sans extraction antérieure, toutes les ressources sont demandées."""
    requetes: list[httpx.Request] = []
    extraire_type(ConnexionSimulee(None), serveur([[]], requetes), "http://fhir", "Patient")
    assert "_lastUpdated" not in requetes[0].url.params


def test_curseur_bloque_detecte(monkeypatch):
    """Une page pleine de ressources à la même date ferait boucler : l'erreur est explicite."""
    monkeypatch.setattr(extraction_fhir, "TAILLE_PAGE", 2)
    meme_date = [ressource(1, "2026-12-01T10:00:00Z"), ressource(2, "2026-12-01T10:00:00Z")]
    with pytest.raises(ErreurPagination):
        extraire_type(ConnexionSimulee(None), serveur([meme_date, meme_date], []), "http://fhir", "Encounter")
