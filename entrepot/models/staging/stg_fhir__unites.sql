-- Unités fonctionnelles : ressources FHIR Location, reliées au référentiel par le code UF.

select
    id_ressource                               as location_fhir_id,
    contenu -> 'identifier' -> 0 ->> 'value'   as code_uf,
    contenu ->> 'name'                         as libelle_fhir
from {{ source('bronze_fhir', 'ressources') }}
where type_ressource = 'Location'
