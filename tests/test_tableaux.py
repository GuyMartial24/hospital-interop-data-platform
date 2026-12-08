"""Tests du provisionnement Metabase : définitions des questions et idempotence des appels API."""

import json

import httpx

from tableaux.provisionner_metabase import QUESTIONS, REQUETES, Metabase, Question


def test_chaque_question_a_sa_requete_et_inversement():
    """Chaque question pointe vers un fichier SQL existant, et aucun fichier SQL n'est orphelin."""
    fichiers = {chemin.stem for chemin in REQUETES.glob("*.sql")}
    assert {q.fichier for q in QUESTIONS} == fichiers
    assert len({q.nom for q in QUESTIONS}) == len(QUESTIONS), "noms de questions en double"


def test_requetes_en_lecture_seule_sur_gold():
    """Les requêtes ne lisent que la couche gold et ne modifient rien."""
    for question in QUESTIONS:
        sql = question.sql.lower()
        assert "gold." in sql, question.fichier
        for interdit in ("bronze", "silver.", "insert ", "update ", "delete ", "drop ", "create "):
            assert interdit not in sql, f"{question.fichier} contient « {interdit} »"


def test_cartes_dans_la_grille_sans_chevauchement():
    """Les cartes tiennent dans la grille de 24 colonnes, sous le bandeau, sans se chevaucher."""
    occupees: set[tuple[int, int]] = set()
    for question in QUESTIONS:
        ligne, colonne, largeur, hauteur = question.position
        assert ligne >= 2 and colonne + largeur <= 24, question.nom
        cases = {(ligne + i, colonne + j) for i in range(hauteur) for j in range(largeur)}
        assert not cases & occupees, f"{question.nom} chevauche une autre carte"
        occupees |= cases


def test_question_existante_mise_a_jour_sans_doublon():
    """Relancer le provisionnement met à jour une question existante (PUT) au lieu d'en créer une (POST)."""
    appels = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        """Enregistre l'appel et renvoie une carte factice."""
        appels.append((requete.method, requete.url.path, json.loads(requete.content)))
        return httpx.Response(200, json={"id": 42})

    metabase = Metabase("http://metabase.test")
    metabase.http = httpx.Client(base_url="http://metabase.test", transport=httpx.MockTransport(repondre))
    question = Question("dms", "DMS", "scalar", (2, 0, 6, 3))

    assert metabase.question(question, base=1, collection=7, existantes={"DMS": 42}) == 42
    assert metabase.question(question, base=1, collection=7, existantes={}) == 42

    (methode1, chemin1, corps1), (methode2, chemin2, _) = appels
    assert (methode1, chemin1) == ("PUT", "/api/card/42")
    assert (methode2, chemin2) == ("POST", "/api/card")
    assert corps1["dataset_query"] == {"type": "native", "native": {"query": question.sql}, "database": 1}
    assert corps1["collection_id"] == 7
