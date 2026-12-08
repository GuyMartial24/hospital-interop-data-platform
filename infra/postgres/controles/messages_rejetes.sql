-- Contrôle de la CI : nombre de messages non acceptés (attendu : 0)
SELECT count(*) FROM bronze.hl7_messages WHERE code_ack <> 'AA';
