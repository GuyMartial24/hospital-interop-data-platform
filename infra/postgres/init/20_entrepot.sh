#!/bin/sh
# Rôle « entrepot » : utilisé par l'extraction FHIR et dbt (les tableaux de bord
# utilisent le rôle « lecture », limité à gold : voir 40_lecture.sh).
# Il possède les schémas de l'entrepôt (bronze_fhir, silver, gold, snapshots) et
# n'a AUCUN droit sur le schéma bronze, qui contient les messages HL7 identifiants :
# la séparation entre zone d'interopérabilité et entrepôt est appliquée par la base.
# Exécuté une seule fois, au premier démarrage de PostgreSQL (volume vide).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v mdp="$ENTREPOT_PASSWORD" -v base="$POSTGRES_DB" <<'SQL'
CREATE ROLE entrepot LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE :"base" TO entrepot;

-- Schémas de l'entrepôt, propriété du rôle entrepot
CREATE SCHEMA IF NOT EXISTS bronze_fhir AUTHORIZATION entrepot;
CREATE SCHEMA IF NOT EXISTS silver AUTHORIZATION entrepot;
CREATE SCHEMA IF NOT EXISTS gold AUTHORIZATION entrepot;
CREATE SCHEMA IF NOT EXISTS snapshots AUTHORIZATION entrepot;

-- Zone d'interopérabilité : aucun accès pour l'entrepôt
REVOKE ALL ON SCHEMA bronze FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA bronze FROM PUBLIC;
SQL
