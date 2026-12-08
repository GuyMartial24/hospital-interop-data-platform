-- OMOP CDM 5.4 : PERSON. Une ligne par patient pseudonymisé.
-- Race et ethnicité : non renseignées (concept 0). Leur collecte est encadrée en
-- France (article 6 de la loi Informatique et Libertés) et absente des flux ADT.

select
    {{ id_omop('p.patient_pseudo') }}       as person_id,
    coalesce(g.concept_id, 0)               as gender_concept_id,
    p.annee_naissance                       as year_of_birth,
    p.mois_naissance                        as month_of_birth,
    null::int                               as day_of_birth,       -- non transmis : pseudonymisation
    null::timestamp                         as birth_datetime,
    0                                       as race_concept_id,
    0                                       as ethnicity_concept_id,
    null::int                               as location_id,
    null::int                               as provider_id,
    null::int                               as care_site_id,
    p.patient_pseudo                        as person_source_value,
    p.sexe_fhir                             as gender_source_value,
    0                                       as gender_source_concept_id,
    null::text                              as race_source_value,
    0                                       as race_source_concept_id,
    null::text                              as ethnicity_source_value,
    0                                       as ethnicity_source_concept_id
from {{ ref('stg_fhir__patients') }} as p
left join {{ ref('correspondances_omop') }} as g
    on g.domaine = 'genre' and g.code_source = p.sexe_fhir
