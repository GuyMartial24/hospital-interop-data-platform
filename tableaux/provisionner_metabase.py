"""Crée le tableau de bord « Pilotage hospitalier » dans Metabase, par son API REST.

Les questions sont des requêtes SQL versionnées (dossier tableaux/requetes) sur la
couche gold. Le script est idempotent : relancé, il met à jour les questions et la
disposition du tableau de bord au lieu de créer des doublons. Metabase devient ainsi
reconstructible à l'identique (`docker compose run --rm tableaux`), comme le reste
de la pile ; rien n'est configuré à la main dans l'interface.

Étapes :
  1. premier démarrage : création du compte administrateur (variables d'environnement) ;
  2. connexion à l'entrepôt avec le rôle « lecture » (gold seule, lecture seule) ;
  3. collection, questions, puis disposition du tableau de bord.

Lancement : python tableaux/provisionner_metabase.py
"""

from __future__ import annotations

import logging
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

journal = logging.getLogger("tableaux")

REQUETES = Path(__file__).resolve().parent / "requetes"
NOM_BASE = "Entrepôt de santé (gold)"
NOM_COLLECTION = "Pilotage hospitalier"
NOM_TABLEAU = "Pilotage hospitalier : activité et lits"
SCHEMA_EXPOSE = "gold"

PRESENTATION = (
    "Données **100 % synthétiques** (Synthea) et **pseudonymisées**, rafraîchies toutes les 10 minutes "
    "par Airflow : HL7 v2 → FHIR R4 → OMOP → étoile. Occupation : présents à minuit / lits installés."
)

# Dates, heures et nombres à la française (Metabase affiche sinon « décembre 8, 2026, 5:25 PM »)
FORMATS = {
    "type/Temporal": {"date_style": "D/M/YYYY", "date_abbreviate": False, "time_style": "HH:mm"},
    "type/Number": {"number_separators": ", "},
}


@dataclass(frozen=True)
class Question:
    """Une question Metabase : requête SQL, type de graphique et position sur le tableau de bord."""

    fichier: str
    nom: str
    affichage: str
    position: tuple[int, int, int, int]  # ligne, colonne, largeur, hauteur (grille de 24 colonnes)
    reglages: dict = field(default_factory=dict)

    @property
    def sql(self) -> str:
        """Texte de la requête, lu dans tableaux/requetes."""
        return (REQUETES / f"{self.fichier}.sql").read_text(encoding="utf-8")


def graphique(dimensions: list[str], mesures: list[str], **options: object) -> dict:
    """Réglages d'un graphique Metabase (axes, séries) à partir des noms de colonnes."""
    return {"graph.dimensions": dimensions, "graph.metrics": mesures, **options}


QUESTIONS = [
    # Ligne 1 : indicateurs clés
    Question("patients_presents", "Patients présents", "scalar", (2, 0, 6, 3)),
    Question("admissions_24h", "Admissions sur 24 h", "scalar", (2, 6, 6, 3)),
    Question("dms", "DMS hospitalisation (jours)", "scalar", (2, 12, 6, 3)),
    Question("taux_occupation_30j", "Occupation sur 30 jours (%)", "scalar", (2, 18, 6, 3)),
    # Suivi en direct : une admission envoyée en HL7 apparaît ici
    Question("dernieres_admissions", "Dernières admissions", "table", (5, 0, 24, 6)),
    Question(
        "patients_presents_par_service",
        "Patients présents par service",
        "row",
        (11, 0, 12, 7),
        graphique(["Service"], ["Patients présents"], **{"graph.show_values": True}),
    ),
    Question(
        "occupation_par_jour",
        "Taux d'occupation par jour",
        "line",
        (11, 12, 12, 7),
        graphique(["Jour"], ["Taux d'occupation (%)"], **{"graph.y_axis.min": 0}),
    ),
    # Activité
    Question(
        "admissions_par_jour",
        "Admissions par jour",
        "line",
        (18, 0, 12, 6),
        graphique(["Jour", "Type"], ["Admissions"]),
    ),
    Question(
        "admissions_par_mois_pole",
        "Admissions par mois et par pôle",
        "bar",
        (18, 12, 12, 6),
        graphique(["Mois", "Pôle"], ["Admissions"], **{"stackable.stack_type": "stacked"}),
    ),
    # Services et patients
    Question(
        "occupation_par_service",
        "Taux d'occupation par service sur 30 jours",
        "row",
        (24, 0, 12, 7),
        graphique(["Service"], ["Taux d'occupation (%)"], **{"graph.show_values": True}),
    ),
    Question(
        "dms_par_service",
        "Durée moyenne de séjour par service",
        "row",
        (24, 12, 12, 7),
        graphique(["Service"], ["DMS (jours)"], **{"graph.show_values": True}),
    ),
    Question(
        "pyramide_ages",
        "Pyramide des âges des patients hospitalisés",
        "row",
        # Hauteur 9 : en dessous, le graphique en barres horizontales manque de place pour
        # les 10 tranches et Metabase regroupe les dernières dans « Other »
        (31, 0, 12, 9),
        graphique(["Tranche d'âge", "Sexe"], ["Patients"], **{"stackable.stack_type": "stacked"}),
    ),
    Question(
        "modes_entree",
        "Hospitalisations par mode d'entrée",
        "row",
        (31, 12, 12, 9),
        graphique(["Mode d'entrée"], ["Hospitalisations"], **{"graph.show_values": True}),
    ),
]


class Metabase:
    """Client minimal de l'API REST de Metabase (session administrateur)."""

    def __init__(self, url: str) -> None:
        """Prépare le client HTTP ; la session est ouverte par connecter()."""
        self.http = httpx.Client(base_url=url, timeout=60)

    def attendre(self, delai_max: int = 300) -> None:
        """Attend que Metabase réponde « ok » sur /api/health (démarrage de la JVM)."""
        limite = time.monotonic() + delai_max
        while time.monotonic() < limite:
            try:
                if self.http.get("/api/health").json().get("status") == "ok":
                    return
            except (httpx.HTTPError, ValueError):
                pass
            time.sleep(5)
        raise TimeoutError(f"Metabase ne répond pas après {delai_max} s")

    def appel(self, methode: str, chemin: str, **kwargs: object) -> object:
        """Envoie une requête à l'API et renvoie le JSON ; lève une erreur explicite si refusée."""
        reponse = self.http.request(methode, chemin, **kwargs)
        if reponse.is_error:
            raise RuntimeError(f"{methode} {chemin} -> {reponse.status_code} : {reponse.text[:300]}")
        return reponse.json() if reponse.content else None

    def initialiser(self, email: str, mot_de_passe: str) -> None:
        """Crée le compte administrateur au tout premier démarrage (sans effet ensuite)."""
        proprietes = self.appel("GET", "/api/session/properties")
        if proprietes.get("has-user-setup"):
            return
        self.appel(
            "POST",
            "/api/setup",
            json={
                "token": proprietes["setup-token"],
                "user": {
                    "first_name": "Admin",
                    "last_name": "Démo",
                    "email": email,
                    "password": mot_de_passe,
                    "site_name": "Hôpital de démonstration",
                },
                "prefs": {
                    "site_name": "Hôpital de démonstration",
                    "site_locale": "fr",
                    "allow_tracking": False,
                },
            },
        )
        journal.info("compte administrateur créé (%s)", email)

    def regler_formats(self) -> None:
        """Applique les formats français des dates, heures et nombres à toute l'instance."""
        self.appel("PUT", "/api/setting/custom-formatting", json={"value": FORMATS})

    def connecter(self, email: str, mot_de_passe: str) -> None:
        """Ouvre une session administrateur et l'ajoute aux en-têtes des appels suivants."""
        session = self.appel("POST", "/api/session", json={"username": email, "password": mot_de_passe})
        self.http.headers["X-Metabase-Session"] = session["id"]

    def base_entrepot(self, details: dict) -> int:
        """Déclare (ou met à jour) la connexion à l'entrepôt et retire la base d'exemple."""
        bases = self.appel("GET", "/api/database")["data"]
        for base in bases:
            if base["name"] == "Sample Database":
                self.appel("DELETE", f"/api/database/{base['id']}")
        existante = next((b for b in bases if b["name"] == NOM_BASE), None)
        if existante:
            self.appel("PUT", f"/api/database/{existante['id']}", json={"details": details})
            identifiant = existante["id"]
        else:
            identifiant = self.appel(
                "POST", "/api/database", json={"engine": "postgres", "name": NOM_BASE, "details": details}
            )["id"]
            journal.info("connexion à l'entrepôt créée (rôle lecture, schéma %s)", SCHEMA_EXPOSE)
        self.appel("POST", f"/api/database/{identifiant}/sync_schema")
        return identifiant

    def collection(self) -> int:
        """Renvoie l'identifiant de la collection du pilotage, créée au besoin.

        Archive au passage la collection d'exemples livrée avec Metabase, dont les
        questions portent sur la base d'exemple supprimée.
        """
        identifiant = None
        for element in self.appel("GET", "/api/collection"):
            if element.get("archived") or not isinstance(element.get("id"), int):
                continue
            if element.get("is_sample"):
                self.appel("PUT", f"/api/collection/{element['id']}", json={"archived": True})
            elif element.get("name") == NOM_COLLECTION:
                identifiant = element["id"]
        if identifiant is not None:
            return identifiant
        return self.appel(
            "POST",
            "/api/collection",
            json={
                "name": NOM_COLLECTION,
                "description": "Tableaux de bord générés par le dépôt (ne pas modifier à la main)",
            },
        )["id"]

    def elements(self, collection: int, modele: str) -> dict[str, int]:
        """Questions ou tableaux de bord déjà présents dans la collection, par nom."""
        reponse = self.appel("GET", f"/api/collection/{collection}/items", params={"models": modele})
        return {element["name"]: element["id"] for element in reponse["data"]}

    def question(self, question: Question, base: int, collection: int, existantes: dict[str, int]) -> int:
        """Crée ou met à jour une question SQL et renvoie son identifiant."""
        corps = {
            "name": question.nom,
            "display": question.affichage,
            "collection_id": collection,
            "dataset_query": {"type": "native", "native": {"query": question.sql}, "database": base},
            "visualization_settings": question.reglages,
        }
        if question.nom in existantes:
            self.appel("PUT", f"/api/card/{existantes[question.nom]}", json=corps)
            return existantes[question.nom]
        return self.appel("POST", "/api/card", json=corps)["id"]

    def archiver_obsoletes(self, existantes: dict[str, int]) -> None:
        """Archive les questions de la collection absentes du dépôt (renommées ou retirées)."""
        attendues = {question.nom for question in QUESTIONS}
        for nom, identifiant in existantes.items():
            if nom not in attendues:
                self.appel("PUT", f"/api/card/{identifiant}", json={"archived": True})
                journal.info("question retirée du dépôt, archivée : %s", nom)

    def tableau_de_bord(self, collection: int, cartes: list[tuple[Question, int]]) -> int:
        """Crée le tableau de bord au besoin, puis remplace sa disposition par celle du dépôt."""
        existants = self.elements(collection, "dashboard")
        identifiant = existants.get(NOM_TABLEAU)
        if identifiant is None:
            corps = {"name": NOM_TABLEAU, "collection_id": collection}
            identifiant = self.appel("POST", "/api/dashboard", json=corps)["id"]
        texte = {
            "id": -1,
            "card_id": None,
            "row": 0,
            "col": 0,
            "size_x": 24,
            "size_y": 2,
            "visualization_settings": {
                "virtual_card": {"display": "text", "visualization_settings": {}, "dataset_query": {}},
                "text": PRESENTATION,
            },
        }
        dispositions = [texte] + [
            {
                "id": -(rang + 2),  # identifiants négatifs : nouvelles cartes à créer
                "card_id": identifiant_carte,
                "row": question.position[0],
                "col": question.position[1],
                "size_x": question.position[2],
                "size_y": question.position[3],
                "parameter_mappings": [],
                "visualization_settings": {},
            }
            for rang, (question, identifiant_carte) in enumerate(cartes)
        ]
        # Épinglé en tête de la collection, pour qu'il passe avant les questions isolées
        corps = {"dashcards": dispositions, "collection_position": 1}
        self.appel("PUT", f"/api/dashboard/{identifiant}", json=corps)
        return identifiant

    def page_accueil(self, tableau: int) -> None:
        """Fait du tableau de bord la page d'accueil de Metabase (au lieu de l'accueil générique)."""
        self.appel("PUT", "/api/setting/custom-homepage", json={"value": True})
        self.appel("PUT", "/api/setting/custom-homepage-dashboard", json={"value": tableau})


def main() -> int:
    """Provisionne Metabase de bout en bout et affiche l'adresse du tableau de bord."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    email = os.environ["METABASE_ADMIN_EMAIL"]
    mot_de_passe = os.environ["METABASE_ADMIN_PASSWORD"]

    metabase = Metabase(os.environ.get("METABASE_URL", "http://localhost:3000"))
    metabase.attendre()
    metabase.initialiser(email, mot_de_passe)
    metabase.connecter(email, mot_de_passe)

    base = metabase.base_entrepot(
        {
            "host": os.environ.get("ENTREPOT_HOTE", "postgres"),
            "port": int(os.environ.get("ENTREPOT_PORT", "5432")),
            "dbname": os.environ.get("POSTGRES_DB", "interop"),
            "user": "lecture",
            "password": os.environ["LECTURE_PASSWORD"],
            "ssl": False,
            "schema-filters-type": "inclusion",
            "schema-filters-patterns": SCHEMA_EXPOSE,
        }
    )
    metabase.regler_formats()
    collection = metabase.collection()
    existantes = metabase.elements(collection, "card")
    cartes = [(q, metabase.question(q, base, collection, existantes)) for q in QUESTIONS]
    tableau = metabase.tableau_de_bord(collection, cartes)
    metabase.archiver_obsoletes(existantes)
    metabase.page_accueil(tableau)

    journal.info("%s questions à jour ; tableau de bord : /dashboard/%s", len(cartes), tableau)
    return 0


if __name__ == "__main__":
    sys.exit(main())
