-- Fait séjour : une ligne par séjour, avec ses mesures (durée, âge) et ses clés de dimension.
-- Le service est celui en vigueur à la date d'admission (jointure SCD2 sur dim_service).

with sejours as (
    select
        v.visit_occurrence_id,
        v.person_id,
        v.care_site_id,
        v.visit_concept_id,
        v.admitted_from_source_value                       as mode_entree_code,
        s.mode_sortie_code,
        s.debut_local,
        s.fin_local,
        s.en_cours,
        s.message_source,
        p.year_of_birth,
        p.month_of_birth,
        -- Venue par les urgences : la visite précédente est un passage aux urgences de moins de 24 h
        prec.visit_concept_id = 9203
            and s.debut_local - prec.visit_start_datetime <= interval '24 hours' as venu_des_urgences
    from {{ ref('visit_occurrence') }} as v
    join {{ ref('stg_fhir__sejours') }} as s on s.sejour_pseudo = v.visit_source_value
    join {{ ref('person') }} as p on p.person_id = v.person_id
    left join {{ ref('visit_occurrence') }} as prec on prec.visit_occurrence_id = v.preceding_visit_occurrence_id
),

mesures as (
    select
        *,
        extract(epoch from (fin_local - debut_local)) / 3600.0                              as duree_heures,
        -- Âge à l'admission, calculé au mois près (le jour de naissance n'est pas transmis)
        floor((extract(year from debut_local) * 12 + extract(month from debut_local)
               - (year_of_birth * 12 + coalesce(month_of_birth, 6))) / 12)::int             as age_admission
    from sejours
)

select
    m.visit_occurrence_id                                       as sejour_key,
    m.person_id                                                 as patient_key,
    ds.service_key,
    to_char(m.debut_local, 'YYYYMMDD')::int                     as date_entree_key,
    to_char(m.fin_local, 'YYYYMMDD')::int                       as date_sortie_key,
    m.mode_entree_code,
    case when m.en_cours then 'en-cours' else m.mode_sortie_code end as mode_sortie_code,
    case m.visit_concept_id when 9203 then 'Urgences' else 'Hospitalisation' end as type_sejour,
    m.debut_local                                               as date_heure_entree,
    m.fin_local                                                 as date_heure_sortie,
    m.en_cours,
    m.mode_sortie_code = 'exp'                                  as deces,
    coalesce(m.venu_des_urgences, false)                        as venu_des_urgences,
    round(m.duree_heures::numeric, 2)                           as duree_heures,
    round((m.duree_heures / 24.0)::numeric, 2)                  as duree_jours,
    (m.fin_local::date - m.debut_local::date)                   as nb_nuits,
    m.age_admission,
    case
        when m.age_admission < 18 then '0-17 ans'
        when m.age_admission < 40 then '18-39 ans'
        when m.age_admission < 60 then '40-59 ans'
        when m.age_admission < 75 then '60-74 ans'
        else '75 ans et plus'
    end                                                         as tranche_age,
    m.message_source
from mesures as m
left join {{ ref('dim_service') }} as ds
    on ds.code_uf = m.care_site_id::text
   and m.debut_local >= ds.valide_du
   and m.debut_local < ds.valide_au
