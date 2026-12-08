-- OMOP CDM 5.4 : DEATH. Décès constatés à la sortie d'un séjour (mode de sortie « exp »).

select
    {{ id_omop('p.patient_pseudo') }}       as person_id,
    min(s.fin_local)::date                  as death_date,
    min(s.fin_local)                        as death_datetime,
    32817                                   as death_type_concept_id,   -- EHR
    0                                       as cause_concept_id,
    null::text                              as cause_source_value,
    0                                       as cause_source_concept_id
from {{ ref('stg_fhir__sejours') }} as s
join {{ ref('stg_fhir__patients') }} as p using (patient_fhir_id)
where s.mode_sortie_code = 'exp'
group by p.patient_pseudo
