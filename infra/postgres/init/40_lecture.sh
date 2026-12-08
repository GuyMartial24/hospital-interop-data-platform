#!/bin/sh
# Rôle « lecture » : utilisé par Metabase (et toute requête libre ou générée par IA).
# Il ne lit que la couche gold, déjà pseudonymisée et contrôlée par les tests dbt :
#   - lecture seule imposée par la base (default_transaction_read_only) ;
#   - requêtes longues interrompues (statement_timeout) ;
#   - aucun droit sur bronze, bronze_fhir ni silver.
# Les privilèges par défaut couvrent les tables que dbt recrée à chaque exécution.
# Exécuté une seule fois, au premier démarrage de PostgreSQL (volume vide).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v mdp="$LECTURE_PASSWORD" -v base="$POSTGRES_DB" <<'SQL'
CREATE ROLE lecture LOGIN PASSWORD :'mdp';
ALTER ROLE lecture SET default_transaction_read_only = on;
ALTER ROLE lecture SET statement_timeout = '30s';
GRANT CONNECT ON DATABASE :"base" TO lecture;
GRANT USAGE ON SCHEMA gold TO lecture;
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO lecture;
ALTER DEFAULT PRIVILEGES FOR ROLE entrepot IN SCHEMA gold GRANT SELECT ON TABLES TO lecture;
SQL
