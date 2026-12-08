-- Contrôle de la CI : messages acceptés pas encore acheminés vers FHIR
SELECT count(*) FROM bronze.hl7_messages WHERE statut_routage = 'a_router';
