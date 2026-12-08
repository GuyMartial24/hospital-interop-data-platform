"""DAG « chaine_entrepot » : alimente l'entrepôt à partir du serveur FHIR, toutes les 10 minutes.

Enchaînement :

    verifier_serveur_fhir -> extraction_fhir -> dbt_seeds -> dbt_staging -> dbt_silver_omop -> dbt_gold
                                                dbt_seeds -> dbt_snapshot_referentiels -----> dbt_gold

Chaque étape dbt utilise « dbt build » : les modèles de la couche sont construits
puis testés, et une couche dont un test échoue bloque les couches suivantes.
Les tableaux de bord ne lisent donc jamais une couche gold construite sur des
données qui n'ont pas passé les contrôles.

Le code (package interop, projet dbt) est monté en lecture seule dans le conteneur ;
dbt et interop tournent dans un environnement Python séparé de celui d'Airflow.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

PYTHON_OUTILS = "/opt/outils/bin/python"
DBT = (
    "cd /opt/projet/entrepot && /opt/outils/bin/dbt build --profiles-dir . "
    # Le projet est monté en lecture seule : artefacts et journaux de dbt vont dans /tmp
    "--target-path /tmp/dbt/target --log-path /tmp/dbt/logs "
    # « buildable » : un test qui relie deux couches (ex. staging et OMOP) ne s'exécute
    # qu'avec la dernière des deux, une fois ses deux parents à jour
    "--indirect-selection buildable --select {selection}"
)

PARAMETRES_PAR_DEFAUT = {
    "owner": "cellule-donnees",
    "retries": 2,
    "retry_delay": timedelta(minutes=1),
}


def etape_dbt(task_id: str, selection: str, documentation: str) -> BashOperator:
    """Tâche Airflow qui construit et teste une sélection de modèles dbt."""
    return BashOperator(
        task_id=task_id,
        bash_command=DBT.format(selection=selection),
        append_env=True,  # garde les variables du conteneur (mot de passe du rôle entrepot)
        doc_md=documentation,
    )


with DAG(
    dag_id="chaine_entrepot",
    description="FHIR -> bronze_fhir -> OMOP (silver) -> étoile (gold), avec tests à chaque couche",
    schedule="*/10 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args=PARAMETRES_PAR_DEFAUT,
    tags=["entrepot", "dbt", "fhir"],
    doc_md=__doc__,
) as dag:
    verifier_serveur_fhir = BashOperator(
        task_id="verifier_serveur_fhir",
        bash_command='curl --fail --silent --show-error --output /dev/null "$FHIR_URL/metadata"',
        append_env=True,
        doc_md="Le serveur FHIR répond-il ? Sinon, inutile d'aller plus loin (nouvel essai automatique).",
    )

    extraction_fhir = BashOperator(
        task_id="extraction_fhir",
        bash_command=f"{PYTHON_OUTILS} -m interop.extraction_fhir",
        append_env=True,
        doc_md="Copie incrémentale des ressources FHIR modifiées vers bronze_fhir (rôle entrepot).",
    )

    dbt_seeds = etape_dbt(
        "dbt_seeds",
        "resource_type:seed",
        "Référentiels : unités fonctionnelles et correspondances vers les concepts OMOP.",
    )
    dbt_snapshot = etape_dbt(
        "dbt_snapshot_referentiels",
        "resource_type:snapshot",
        "Historisation SCD2 du référentiel des UF (réorganisations de pôles).",
    )
    dbt_staging = etape_dbt(
        "dbt_staging",
        "staging",
        "Ressources FHIR typées ; contrôles RGPD (aucun nom ni adresse, étiquette PSEUDED).",
    )
    dbt_silver = etape_dbt(
        "dbt_silver_omop",
        "silver",
        "Modèle OMOP CDM 5.4 : person, visit_occurrence, care_site, death.",
    )
    dbt_gold = etape_dbt(
        "dbt_gold",
        "gold",
        "Modèle en étoile du pilotage : séjours, occupation des lits, dimensions.",
    )

    verifier_serveur_fhir >> extraction_fhir >> dbt_seeds
    dbt_seeds >> dbt_staging >> dbt_silver >> dbt_gold
    dbt_seeds >> dbt_snapshot >> dbt_gold
