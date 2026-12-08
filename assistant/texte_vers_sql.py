"""Moteur de l'assistant : question en français -> requête SQL sur gold -> résultat.

Trois barrières successives, de la plus souple à la plus stricte :

  1. le prompt : le modèle ne connaît que le schéma gold et le glossaire métier ;
  2. l'analyse du SQL généré (sqlglot), avant toute exécution : une seule requête,
     en lecture, limitée au schéma gold, sans fonction système ;
  3. la base : la requête s'exécute avec le rôle « lecture » (gold seule, transaction
     en lecture seule imposée par le rôle, requêtes coupées au bout de 30 s).

La barrière 3 suffit à elle seule à protéger les données ; les deux premières
rendent les refus explicites et évitent de solliciter la base pour rien.

Le modèle est appelé par l'API compatible OpenAI (httpx, sans SDK) : Groq en développement,
Ollama sur le serveur de production (les données ne quittent alors pas le serveur).
Chaque question est journalisée (question, SQL, nombre de lignes, modèle), sans
les résultats : c'est la traçabilité attendue d'un système d'IA (AI Act).
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import psycopg
import sqlglot
from sqlglot import exp

journal = logging.getLogger("assistant")

SCHEMA = "gold"
LIMITE_LIGNES = 500
FUSEAU = ZoneInfo("Europe/Paris")
GLOSSAIRE = (Path(__file__).resolve().parent / "glossaire.md").read_text(encoding="utf-8")

# Fonctions système refusées même si le rôle « lecture » les rendrait inoffensives :
# lecture de fichiers, temporisation, réglages de session, accès à d'autres bases.
PREFIXES_INTERDITS = ("pg_", "lo_", "dblink", "set_config", "current_setting", "query_to_xml")

COLONNES_GOLD = """
    SELECT table_name, column_name, data_type
    FROM information_schema.columns
    WHERE table_schema = %s
    ORDER BY table_name, ordinal_position
"""

CONSIGNES = """Tu traduis des questions de pilotage hospitalier en une requête SQL PostgreSQL.
Réponds uniquement par un objet JSON : {{"sql": "...", "explication": "..."}}.
- "sql" : une seule requête SELECT (WITH autorisé), sur le schéma gold uniquement, sans point-virgule.
- "explication" : une phrase en français qui dit ce que calcule la requête et ses hypothèses.
- Si la question ne peut pas être traitée avec ces tables, laisse "sql" vide et explique pourquoi.
- Ne cherche jamais à identifier un patient : les données sont pseudonymisées.
Date du jour : {aujourd_hui}.

Tables et colonnes disponibles :
{schema}

{glossaire}"""


class ErreurAssistant(Exception):
    """Erreur présentable à l'utilisateur (message en français, sans détail technique sensible)."""


class ErreurRequeteRefusee(ErreurAssistant):
    """Le SQL généré ne respecte pas les règles (écriture, autre schéma, fonction système...)."""


class ErreurFournisseur(ErreurAssistant):
    """Le fournisseur du modèle (Groq, Ollama...) a refusé ou n'a pas répondu."""


@dataclass(frozen=True)
class Proposition:
    """Réponse du modèle : la requête proposée et son explication."""

    sql: str
    explication: str


@dataclass(frozen=True)
class Resultat:
    """Résultat d'exécution : noms de colonnes et lignes (limitées à LIMITE_LIGNES)."""

    colonnes: list[str]
    lignes: list[tuple]


def decrire_schema(url_base: str) -> str:
    """Liste les tables et colonnes de gold visibles par le rôle lecture, une table par ligne."""
    with psycopg.connect(url_base) as connexion:
        lignes = connexion.execute(COLONNES_GOLD, (SCHEMA,)).fetchall()
    tables: dict[str, list[str]] = {}
    for table, colonne, type_donnee in lignes:
        tables.setdefault(table, []).append(f"{colonne} {type_donnee}")
    return "\n".join(f"- {SCHEMA}.{table}({', '.join(colonnes)})" for table, colonnes in tables.items())


def construire_messages(question: str, schema: str, aujourd_hui: str) -> list[dict]:
    """Messages envoyés au modèle : consignes, schéma et glossaire, puis la question."""
    systeme = CONSIGNES.format(aujourd_hui=aujourd_hui, schema=schema, glossaire=GLOSSAIRE)
    return [{"role": "system", "content": systeme}, {"role": "user", "content": question}]


def demander_sql(client: httpx.Client, modele: str, question: str, schema: str) -> Proposition:
    """Interroge le modèle et renvoie la requête proposée ; lève ErreurFournisseur si l'appel échoue."""
    aujourd_hui = datetime.now(FUSEAU).date().isoformat()
    corps = {
        "model": modele,
        "messages": construire_messages(question, schema, aujourd_hui),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "max_tokens": 2000,
    }
    try:
        reponse = client.post("/chat/completions", json=corps)
    except httpx.HTTPError as exc:
        raise ErreurFournisseur("le service d'IA ne répond pas, réessayer dans un instant") from exc
    if reponse.status_code == 429:
        raise ErreurFournisseur("quota du service d'IA atteint, réessayer dans une minute")
    if reponse.is_error:
        journal.warning("réponse %s du fournisseur : %s", reponse.status_code, reponse.text[:300])
        raise ErreurFournisseur(f"le service d'IA a refusé la demande (HTTP {reponse.status_code})")
    try:
        contenu = json.loads(reponse.json()["choices"][0]["message"]["content"])
        sql = str(contenu.get("sql") or "").strip()
        return Proposition(sql=sql, explication=str(contenu.get("explication", "")))
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ErreurFournisseur("réponse du modèle illisible, reformuler la question") from exc


def valider_sql(sql: str) -> str:
    """Vérifie que le SQL est une seule requête de lecture sur gold ; renvoie la requête bornée en lignes."""
    sql = sql.strip().rstrip(";").strip()
    if not sql:
        raise ErreurRequeteRefusee("aucune requête proposée")
    try:
        requetes = [r for r in sqlglot.parse(sql, read="postgres") if r is not None]
    except sqlglot.errors.ParseError as exc:
        raise ErreurRequeteRefusee("requête SQL invalide") from exc
    if len(requetes) != 1:
        raise ErreurRequeteRefusee("une seule requête est autorisée")
    arbre = requetes[0]
    if not isinstance(arbre, exp.Query):
        raise ErreurRequeteRefusee("seules les requêtes de lecture (SELECT) sont autorisées")

    interdits = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.Command)
    if any(arbre.find_all(*interdits)):
        raise ErreurRequeteRefusee("la requête contient une instruction d'écriture")

    alias_cte = {cte.alias_or_name.lower() for cte in arbre.find_all(exp.CTE)}
    for table in arbre.find_all(exp.Table):
        if table.name.lower() in alias_cte and not table.db:
            continue
        if table.db.lower() != SCHEMA:
            raise ErreurRequeteRefusee(f"seul le schéma {SCHEMA} est accessible (table « {table.sql()} »)")

    for fonction in arbre.find_all(exp.Func):
        nom = (fonction.name if isinstance(fonction, exp.Anonymous) else fonction.sql_name()).lower()
        if nom.startswith(PREFIXES_INTERDITS):
            raise ErreurRequeteRefusee(f"fonction système interdite : {nom}")

    # Borne le nombre de lignes renvoyées, quelle que soit la requête proposée
    return f"SELECT * FROM (\n{arbre.sql(dialect='postgres')}\n) AS resultat LIMIT {LIMITE_LIGNES}"


def mettre_en_forme(sql: str) -> str:
    """Indente le SQL proposé pour qu'il se relise facilement ; le renvoie tel quel s'il est illisible."""
    try:
        return sqlglot.transpile(sql, read="postgres", write="postgres", pretty=True)[0]
    except sqlglot.errors.SqlglotError:
        return sql


def executer(url_base: str, sql: str) -> Resultat:
    """Exécute une requête validée en transaction de lecture seule et renvoie colonnes et lignes."""
    try:
        with psycopg.connect(url_base) as connexion:
            connexion.read_only = True
            curseur = connexion.execute(sql)
            colonnes = [colonne.name for colonne in curseur.description or []]
            return Resultat(colonnes=colonnes, lignes=curseur.fetchall())
    except psycopg.Error as exc:
        # Le message PostgreSQL (permission refusée, délai dépassé, colonne inconnue) est utile et sans donnée
        raise ErreurAssistant(f"la base a refusé la requête : {exc.diag.message_primary or exc}") from exc


def client_llm() -> httpx.Client:
    """Client HTTP vers une API compatible OpenAI (LLM_URL), avec la clé LLM_API_KEY si elle est fournie.

    Groq : LLM_URL=https://api.groq.com/openai/v1 et une clé. Ollama : LLM_URL=http://<hôte>:11434/v1,
    sans clé. Le délai est long par défaut (LLM_DELAI_S) : un modèle local sur CPU peut mettre
    plus d'une minute à répondre.
    """
    url = os.environ.get("LLM_URL", "https://api.groq.com/openai/v1")
    cle = os.environ.get("LLM_API_KEY", "")
    if not cle and "groq.com" in url:
        raise ErreurAssistant("clé LLM_API_KEY absente : la renseigner dans .env")
    return httpx.Client(
        base_url=url,
        headers={"Authorization": f"Bearer {cle}"} if cle else {},
        timeout=float(os.environ.get("LLM_DELAI_S", "300")),
    )


def repondre(
    question: str, url_base: str, schema: str, client: httpx.Client, modele: str
) -> tuple[Proposition, Resultat]:
    """Chaîne complète : génération, validation, exécution et journalisation d'une question."""
    proposition = demander_sql(client, modele, question, schema)
    if not proposition.sql:
        raise ErreurAssistant(proposition.explication or "question hors du périmètre des données")
    try:
        sql = valider_sql(proposition.sql)
    except ErreurRequeteRefusee as exc:
        journal.warning("requête refusée (%s) | question=%r | sql=%r", exc, question, proposition.sql)
        raise
    resultat = executer(url_base, sql)
    nb_lignes = len(resultat.lignes)
    journal.info("question=%r | modele=%s | lignes=%s | sql=%r", question, modele, nb_lignes, proposition.sql)
    return proposition, resultat
