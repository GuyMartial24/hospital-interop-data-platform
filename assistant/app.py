"""Page Streamlit : poser une question en français sur l'activité de l'hôpital.

La requête SQL générée est toujours affichée avant le résultat : l'utilisateur voit
ce qui a été calculé et peut le vérifier (transparence attendue d'un système d'IA).

Lancement : streamlit run assistant/app.py
"""

from __future__ import annotations

import logging
import os
from datetime import date
from decimal import Decimal
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

from assistant.texte_vers_sql import ErreurAssistant, client_llm, decrire_schema, mettre_en_forme, repondre

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)

URL_BASE = os.environ.get("LECTURE_DATABASE_URL", "")
MODELE = os.environ.get("LLM_MODELE", "openai/gpt-oss-120b")
# Nom du fournisseur affiché dans l'avertissement (transparence : l'utilisateur sait où part sa question)
FOURNISSEUR = urlparse(os.environ.get("LLM_URL", "https://api.groq.com/openai/v1")).hostname

EXEMPLES = [
    "Combien de patients sont présents en ce moment, par service ?",
    "Quelle est la durée moyenne de séjour par pôle sur les 6 derniers mois ?",
    "Quel jour de la semaine compte le plus d'admissions aux urgences ?",
    "Quelle part des hospitalisations vient des urgences, par service ?",
    "Quel a été le taux d'occupation de la pneumologie chaque semaine du dernier trimestre ?",
]


@st.cache_data(ttl=600, show_spinner=False)
def schema_gold() -> str:
    """Description des tables gold, relue au plus toutes les 10 minutes."""
    return decrire_schema(URL_BASE)


def typer(tableau: pd.DataFrame) -> pd.DataFrame:
    """Convertit les colonnes Decimal (numeric PostgreSQL) en nombres et les dates en dates pandas."""
    for nom in tableau.columns:
        valeurs = tableau[nom].dropna()
        if valeurs.empty or tableau[nom].dtype != object:
            continue
        if all(isinstance(v, Decimal) for v in valeurs):
            tableau[nom] = tableau[nom].astype(float)
        elif all(isinstance(v, date) for v in valeurs):
            tableau[nom] = pd.to_datetime(tableau[nom])
    return tableau


def afficher_resultat(tableau: pd.DataFrame) -> None:
    """Affiche le tableau, et un graphique quand le résultat s'y prête (libellé + une mesure)."""
    tableau = typer(tableau)
    st.dataframe(tableau, hide_index=True, width="stretch")
    if len(tableau.columns) == 2 and len(tableau) > 1 and pd.api.types.is_numeric_dtype(tableau.iloc[:, 1]):
        axe, mesure = tableau.columns
        if pd.api.types.is_datetime64_any_dtype(tableau[axe]):
            st.line_chart(tableau, x=axe, y=mesure)
        else:
            st.bar_chart(tableau, x=axe, y=mesure, horizontal=True, sort=False)


def main() -> None:
    """Construit la page : avertissement, exemples, question, puis SQL et résultat."""
    st.set_page_config(page_title="Assistant de pilotage", layout="wide")
    st.title("Assistant de pilotage hospitalier")
    st.info(
        "Questions en langage naturel sur l'entrepôt (couche gold). Données **100 % synthétiques et "
        "pseudonymisées**. La requête SQL est **générée par une IA** "
        f"(`{MODELE}`, serveur `{FOURNISSEUR}`) : elle est affichée pour être vérifiée avant toute décision. "
        "Outil d'aide au pilotage, sans usage médical."
    )

    st.caption("Exemples")
    colonnes = st.columns(len(EXEMPLES))
    for colonne, exemple in zip(colonnes, EXEMPLES, strict=True):
        if colonne.button(exemple, width="stretch"):
            st.session_state["question"] = exemple

    question = st.text_area("Votre question", key="question", height=80)
    if not st.button("Interroger", type="primary") or not question.strip():
        return

    try:
        with st.spinner("Génération et exécution de la requête..."), client_llm() as client:
            proposition, resultat = repondre(question.strip(), URL_BASE, schema_gold(), client, MODELE)
    except ErreurAssistant as exc:
        st.error(f"Pas de réponse : {exc}")
        return

    st.markdown(f"**Ce que calcule la requête** : {proposition.explication}")
    st.code(mettre_en_forme(proposition.sql), language="sql")
    afficher_resultat(pd.DataFrame(resultat.lignes, columns=resultat.colonnes))


main()
