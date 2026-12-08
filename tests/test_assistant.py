"""Tests de l'assistant : validation du SQL généré et appel au modèle (simulé)."""

import json

import httpx
import pytest

from assistant.texte_vers_sql import (
    LIMITE_LIGNES,
    ErreurAssistant,
    ErreurFournisseur,
    ErreurRequeteRefusee,
    client_llm,
    construire_messages,
    demander_sql,
    mettre_en_forme,
    repondre,
    valider_sql,
)

ACCEPTEES = [
    "SELECT count(*) FROM gold.fct_sejours WHERE en_cours",
    "select s.libelle_pole, round(avg(f.duree_jours), 1) from gold.fct_sejours f "
    "join gold.dim_service s on s.service_key = f.service_key group by 1 order by 2 desc;",
    "WITH par_jour AS (SELECT date_entree_key, count(*) AS n FROM gold.fct_sejours GROUP BY 1) "
    "SELECT d.libelle_jour, avg(p.n) FROM par_jour p "
    "JOIN gold.dim_date d ON d.date_key = p.date_entree_key GROUP BY 1",
    "SELECT libelle_uf FROM gold.dim_service UNION SELECT mode_entree FROM gold.dim_mode_entree",
]

REFUSEES = {
    "écriture": "DELETE FROM gold.fct_sejours",
    "écriture dans un WITH": "WITH x AS (DELETE FROM gold.fct_sejours RETURNING *) SELECT * FROM x",
    "deux requêtes": "SELECT 1 FROM gold.dim_date; DROP TABLE gold.dim_date",
    "zone HL7": "SELECT message_brut FROM bronze.hl7_messages",
    "couche silver": "SELECT * FROM silver.person",
    "table sans schéma": "SELECT * FROM fct_sejours",
    "catalogue système": "SELECT * FROM information_schema.tables",
    "fonction système": "SELECT pg_read_file('/etc/passwd') FROM gold.dim_date",
    "temporisation": "SELECT pg_sleep(60) FROM gold.dim_date",
    "réglage de session": "SELECT set_config('statement_timeout', '0', false) FROM gold.dim_date",
    "vide": "  ",
    "illisible": "SELECT FROM WHERE (",
    "création": "CREATE TABLE gold.x AS SELECT 1",
}


@pytest.mark.parametrize("sql", ACCEPTEES)
def test_requetes_de_lecture_sur_gold_acceptees_et_bornees(sql):
    """Une lecture sur gold passe la validation et reçoit une limite de lignes."""
    validee = valider_sql(sql)
    assert validee.endswith(f"LIMIT {LIMITE_LIGNES}")
    assert ";" not in validee


@pytest.mark.parametrize("cas", REFUSEES)
def test_requetes_dangereuses_ou_hors_gold_refusees(cas):
    """Écriture, multi-requêtes, autres schémas et fonctions système sont refusés avant exécution."""
    with pytest.raises(ErreurRequeteRefusee):
        valider_sql(REFUSEES[cas])


def test_prompt_contient_schema_glossaire_et_date():
    """Le message système donne au modèle le schéma, les définitions métier et la date du jour."""
    schema = "- gold.fct_sejours(duree_jours numeric)"
    systeme, utilisateur = construire_messages("DMS ?", schema, "2026-12-08")
    assert "gold.fct_sejours(duree_jours numeric)" in systeme["content"]
    assert "DMS (durée moyenne de séjour)" in systeme["content"]
    assert "2026-12-08" in systeme["content"]
    assert utilisateur == {"role": "user", "content": "DMS ?"}


def client_simule(statut: int, contenu: dict | str | None = None) -> httpx.Client:
    """Client HTTP dont chaque appel reçoit la réponse donnée, au format chat/completions."""

    def repondre_appel(requete: httpx.Request) -> httpx.Response:
        """Renvoie la réponse préparée, enrobée comme le ferait l'API compatible OpenAI."""
        texte = contenu if isinstance(contenu, str) else json.dumps(contenu)
        return httpx.Response(statut, json={"choices": [{"message": {"content": texte}}]})

    return httpx.Client(base_url="https://groq.test/v1", transport=httpx.MockTransport(repondre_appel))


def test_proposition_du_modele_lue():
    """La réponse JSON du modèle donne la requête et son explication."""
    client = client_simule(200, {"sql": "SELECT 1 FROM gold.dim_date", "explication": "test"})
    proposition = demander_sql(client, "modele", "question", "schema")
    assert proposition.sql == "SELECT 1 FROM gold.dim_date"
    assert proposition.explication == "test"


@pytest.mark.parametrize(("statut", "contenu"), [(429, None), (500, None), (200, "pas du JSON")])
def test_erreurs_du_fournisseur_traduites(statut, contenu):
    """Quota dépassé, erreur serveur ou réponse illisible donnent un message clair, sans plantage."""
    with pytest.raises(ErreurFournisseur):
        demander_sql(client_simule(statut, contenu or {}), "modele", "question", "schema")


def test_question_hors_perimetre_sans_execution():
    """Si le modèle ne propose pas de SQL, son explication est renvoyée et la base n'est pas sollicitée."""
    client = client_simule(200, {"sql": "", "explication": "aucune table ne décrit les médicaments"})
    with pytest.raises(ErreurAssistant, match="médicaments"):
        repondre("Quels médicaments ?", "postgresql://inutilise", "schema", client, "modele")


def test_requete_refusee_jamais_executee():
    """Un SQL refusé par la validation n'atteint jamais la base (URL invalide jamais utilisée)."""
    client = client_simule(200, {"sql": "SELECT * FROM bronze.hl7_messages", "explication": ""})
    with pytest.raises(ErreurRequeteRefusee):
        repondre("messages bruts ?", "postgresql://inutilise", "schema", client, "modele")


def test_sql_mis_en_forme_pour_relecture():
    """Le SQL affiché est indenté sur plusieurs lignes ; un texte illisible est rendu tel quel."""
    assert "\nFROM gold.dim_date" in mettre_en_forme("select annee from gold.dim_date where mois = 1")
    assert mettre_en_forme("SELECT FROM WHERE (") == "SELECT FROM WHERE ("


def test_client_llm_groq_exige_une_cle_ollama_non(monkeypatch):
    """Groq sans clé est refusé avec un message clair ; Ollama local fonctionne sans clé."""
    monkeypatch.setenv("LLM_URL", "https://api.groq.com/openai/v1")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ErreurAssistant, match="LLM_API_KEY"):
        client_llm()

    monkeypatch.setenv("LLM_URL", "http://host.docker.internal:11434/v1")
    with client_llm() as client:
        assert str(client.base_url) == "http://host.docker.internal:11434/v1/"
        assert "authorization" not in client.headers
