-- Séjours : ressources FHIR Encounter, dates converties en heure locale de l'établissement.

with sejours as (
    select
        id_ressource                                                                as sejour_fhir_id,
        contenu -> 'identifier' -> 0 ->> 'value'                                    as sejour_pseudo,
        split_part(contenu -> 'subject' ->> 'reference', '/', 2)                    as patient_fhir_id,
        split_part(contenu -> 'location' -> 0 -> 'location' ->> 'reference', '/', 2) as location_fhir_id,
        contenu ->> 'status'                                                        as statut,
        contenu -> 'class' ->> 'code'                                               as classe_code,
        contenu -> 'type' -> 0 -> 'coding' -> 0 ->> 'code'                          as type_admission_code,
        (contenu -> 'period' ->> 'start')::timestamptz                              as debut,
        (contenu -> 'period' ->> 'end')::timestamptz                                as fin,
        contenu -> 'hospitalization' -> 'dischargeDisposition' -> 'coding' -> 0 ->> 'code' as mode_sortie_code,
        -- Lien vers le message HL7 d'origine (émetteur et MSH-10), pour la traçabilité
        contenu -> 'meta' ->> 'source'                                              as message_source,
        maj_le
    from {{ source('bronze_fhir', 'ressources') }}
    where type_ressource = 'Encounter'
)

select
    *,
    (debut at time zone '{{ var("fuseau") }}')  as debut_local,
    (fin at time zone '{{ var("fuseau") }}')    as fin_local,
    statut = 'in-progress'                      as en_cours
from sejours
