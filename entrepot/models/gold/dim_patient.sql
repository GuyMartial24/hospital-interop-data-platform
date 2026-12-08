-- Dimension patient : uniquement des attributs pseudonymisés et généralisés.

select
    person_id                                                   as patient_key,
    case gender_concept_id when 8507 then 'Homme' when 8532 then 'Femme' else 'Non renseigné' end as sexe,
    year_of_birth                                               as annee_naissance,
    person_source_value                                         as patient_pseudo
from {{ ref('person') }}
