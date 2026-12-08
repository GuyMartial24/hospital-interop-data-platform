-- OMOP CDM 5.4 : VISIT_OCCURRENCE. Une ligne par séjour (passage aux urgences ou hospitalisation).
-- Séjour en cours : OMOP exige une date de fin ; par convention, la date de
-- l'extraction est utilisée (le statut « en cours » reste porté par la couche gold).

with sejours as (
    select
        s.*,
        p.patient_pseudo,
        u.code_uf
    from {{ ref('stg_fhir__sejours') }} as s
    join {{ ref('stg_fhir__patients') }} as p using (patient_fhir_id)
    left join {{ ref('stg_fhir__unites') }} as u using (location_fhir_id)
),

concepts as (
    select domaine, code_source, concept_id from {{ ref('correspondances_omop') }}
)

select
    {{ id_omop('s.sejour_pseudo') }}                        as visit_occurrence_id,
    {{ id_omop('s.patient_pseudo') }}                       as person_id,
    coalesce(cv.concept_id, 0)                              as visit_concept_id,
    s.debut_local::date                                     as visit_start_date,
    s.debut_local                                           as visit_start_datetime,
    coalesce(s.fin_local, now() at time zone '{{ var("fuseau") }}')::date             as visit_end_date,
    coalesce(s.fin_local, now() at time zone '{{ var("fuseau") }}')                   as visit_end_datetime,
    32817                                                   as visit_type_concept_id,  -- EHR
    null::int                                               as provider_id,
    s.code_uf::int                                          as care_site_id,
    s.sejour_pseudo                                         as visit_source_value,
    0                                                       as visit_source_concept_id,
    coalesce(cp.concept_id, 0)                              as admitted_from_concept_id,
    s.type_admission_code                                   as admitted_from_source_value,
    coalesce(cd.concept_id, 0)                              as discharged_to_concept_id,
    s.mode_sortie_code                                      as discharged_to_source_value,
    -- Séjour précédent du même patient (ex. passage aux urgences avant hospitalisation)
    lag({{ id_omop('s.sejour_pseudo') }}) over (
        partition by s.patient_pseudo order by s.debut, s.sejour_pseudo
    )                                                       as preceding_visit_occurrence_id
from sejours as s
left join concepts as cv on cv.domaine = 'visite' and cv.code_source = s.classe_code
left join concepts as cp on cp.domaine = 'provenance' and cp.code_source = s.type_admission_code
left join concepts as cd on cd.domaine = 'destination' and cd.code_source = s.mode_sortie_code
