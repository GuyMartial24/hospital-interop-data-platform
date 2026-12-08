#!/bin/sh
# Rôle « supervision » : utilisé par le DAG de supervision des flux HL7.
# Il lit les métadonnées des messages (horodatage, type, ACK, statut de routage)
# mais pas leur contenu : la colonne message_brut, qui contient les identités,
# lui est inaccessible (droits accordés colonne par colonne).
# Exécuté une seule fois, au premier démarrage de PostgreSQL (volume vide).
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v mdp="$SUPERVISION_PASSWORD" -v base="$POSTGRES_DB" <<'SQL'
CREATE ROLE supervision LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE :"base" TO supervision;
GRANT USAGE ON SCHEMA bronze TO supervision;
GRANT SELECT (id, recu_le, id_controle, application_emettrice, type_message, evenement,
              code_ack, detail_ack, statut_routage, route_le, erreur_routage)
    ON bronze.hl7_messages TO supervision;
SQL
