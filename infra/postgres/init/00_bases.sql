-- Bases annexes créées au premier démarrage de PostgreSQL.
-- La base principale (POSTGRES_DB) héberge l'entrepôt : bronze, silver, gold.
-- hapi : stockage interne du serveur HAPI FHIR (son propre schéma JPA).

CREATE DATABASE hapi;

-- airflow : métadonnées de l'orchestrateur (DAG, exécutions, journaux de tâches)
CREATE DATABASE airflow;

-- metabase : base applicative de Metabase (questions, tableaux de bord, comptes)
CREATE DATABASE metabase;
