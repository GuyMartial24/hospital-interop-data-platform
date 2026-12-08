-- Rejeu complet vers FHIR depuis la couche bronze (routeur et HAPI arrêtés au préalable).
-- Cas d'usage : changement des règles de conversion ou de pseudonymisation, rotation
-- de la clé. Bronze conservant chaque message tel que reçu, la chaîne aval se
-- reconstruit entièrement, sans rien redemander au logiciel émetteur.

DROP DATABASE IF EXISTS hapi;
CREATE DATABASE hapi;

UPDATE bronze.hl7_messages
SET statut_routage = 'a_router', route_le = NULL, erreur_routage = NULL
WHERE code_ack = 'AA';
