-- Dernières admissions reçues : la ligne du haut apparaît quelques minutes après l'envoi
-- du message ADT^A01 (récepteur MLLP -> FHIR -> entrepôt). Données pseudonymisées.
select
    to_char(f.date_heure_entree, 'DD/MM/YYYY HH24:MI')          as "Entrée",
    s.libelle_uf                                                as "Service",
    f.type_sejour                                               as "Type",
    me.mode_entree                                              as "Mode d'entrée",
    p.sexe                                                      as "Sexe",
    f.tranche_age                                               as "Âge",
    case when f.en_cours then 'présent' else 'sorti' end        as "Statut",
    left(p.patient_pseudo, 12) || '…'                           as "Patient (pseudonyme)"
from gold.fct_sejours as f
join gold.dim_service as s on s.service_key = f.service_key
join gold.dim_patient as p on p.patient_key = f.patient_key
left join gold.dim_mode_entree as me on me.mode_entree_code = f.mode_entree_code
order by f.date_heure_entree desc
limit 15
