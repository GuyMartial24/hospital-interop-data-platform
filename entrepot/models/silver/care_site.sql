-- OMOP CDM 5.4 : CARE_SITE. Une ligne par unité fonctionnelle (UF) de l'établissement.

select
    uf.code_uf::int                         as care_site_id,
    uf.libelle_uf                           as care_site_name,
    0                                       as place_of_service_concept_id,
    null::int                               as location_id,
    uf.code_uf                              as care_site_source_value,
    uf.libelle_pole                         as place_of_service_source_value
from {{ ref('unites_fonctionnelles') }} as uf
