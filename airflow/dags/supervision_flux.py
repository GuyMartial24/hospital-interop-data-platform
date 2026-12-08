"""DAG « supervision_flux_hl7 » : contrôle toutes les 5 minutes que les flux HL7 passent.

La tâche échoue (en rouge dans Airflow) si des messages attendent d'être routés
vers FHIR depuis plus de 15 minutes, si des messages sont en erreur de routage,
ou si le taux de rejet dépasse 5 %. En production, cet échec déclencherait une
alerte (courriel, messagerie d'astreinte) à l'équipe d'interopérabilité.

Le contrôle tourne avec le rôle PostgreSQL « supervision » : il voit les
métadonnées des messages (horodatage, type, ACK, statut) mais jamais leur
contenu, qui contient les identités des patients.
"""

from __future__ import annotations

from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.sdk import DAG

with DAG(
    dag_id="supervision_flux_hl7",
    description="Retard de routage, erreurs et taux de rejet des messages HL7",
    schedule="*/5 * * * *",
    start_date=datetime(2026, 1, 1),
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "cellule-interoperabilite", "retries": 0},
    tags=["supervision", "hl7"],
    doc_md=__doc__,
) as dag:
    BashOperator(
        task_id="controler_flux",
        bash_command="/opt/outils/bin/python -m interop.supervision",
        append_env=True,
        doc_md="Bilan des dernières 24 h ; échec si un seuil est dépassé (voir interop/supervision.py).",
    )
