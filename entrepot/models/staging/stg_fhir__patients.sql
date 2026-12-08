-- Patients : une ligne par ressource FHIR Patient, champs extraits du JSON et typés.
-- Le pseudonyme (HMAC de l'IPP) est la seule clé du patient dans l'entrepôt.

select
    id_ressource                                                    as patient_fhir_id,
    contenu -> 'identifier' -> 0 ->> 'value'                        as patient_pseudo,
    contenu -> 'identifier' -> 0 ->> 'system'                       as systeme_identifiant,
    contenu ->> 'gender'                                            as sexe_fhir,
    left(contenu ->> 'birthDate', 4)::int                           as annee_naissance,
    nullif(substr(contenu ->> 'birthDate', 6, 2), '')::int          as mois_naissance,
    contenu -> 'address' -> 0 ->> 'postalCode'                      as zone_postale,
    -- Contrôle de conformité : la ressource doit porter l'étiquette de pseudonymisation
    coalesce(contenu -> 'meta' -> 'security' @> '[{"code": "PSEUDED"}]', false) as est_pseudonymise,
    -- Garde-fou : présence d'un élément identifiant (attendu : jamais)
    (contenu ? 'name' or contenu -> 'address' -> 0 ? 'line')       as contient_identite,
    maj_le
from {{ source('bronze_fhir', 'ressources') }}
where type_ressource = 'Patient'
