-- Complétude : chaque séjour FHIR extrait a sa visite OMOP (aucune perte de jointure).
select s.sejour_pseudo
from {{ ref('stg_fhir__sejours') }} as s
left join {{ ref('visit_occurrence') }} as v on v.visit_source_value = s.sejour_pseudo
where v.visit_occurrence_id is null
