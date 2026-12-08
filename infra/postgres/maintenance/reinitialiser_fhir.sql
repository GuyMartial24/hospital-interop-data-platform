-- Rejeu complet vers FHIR depuis la couche bronze (routeur et HAPI arrêtés au préalable),
-- puis purge de la copie FHIR de l'entrepôt.
-- Cas d'usage : changement des règles de conversion ou de pseudonymisation, rotation
-- de la clé. Bronze conservant chaque message tel que reçu, la chaîne aval se
-- reconstruit entièrement, sans rien redemander au logiciel émetteur.

DROP DATABASE IF EXISTS hapi;
CREATE DATABASE hapi;

UPDATE bronze.hl7_messages
SET statut_routage = 'a_router', route_le = NULL, erreur_routage = NULL
WHERE code_ack = 'AA';

-- Copie FHIR de l'entrepôt : HAPI attribue de nouveaux identifiants techniques aux
-- ressources recréées. Sans cette purge, l'entrepôt garderait les anciennes en double.
-- La prochaine extraction recharge tout, et dbt reconstruit silver et gold.
DO $$
BEGIN
    IF to_regclass('bronze_fhir.ressources') IS NOT NULL THEN
        TRUNCATE bronze_fhir.ressources;
    END IF;
END $$;
