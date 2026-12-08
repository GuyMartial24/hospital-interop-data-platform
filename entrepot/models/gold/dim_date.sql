-- Dimension calendrier : un jour par ligne, du premier séjour à la date du jour.

with bornes as (
    select
        min(debut_local)::date                                            as premier_jour,
        greatest(max(coalesce(fin_local, debut_local))::date,
                 (now() at time zone '{{ var("fuseau") }}')::date)       as dernier_jour
    from {{ ref('stg_fhir__sejours') }}
),

jours as (
    select generate_series(premier_jour, dernier_jour, interval '1 day')::date as jour
    from bornes
)

select
    to_char(jour, 'YYYYMMDD')::int                                         as date_key,
    jour                                                                   as date,
    extract(year from jour)::int                                           as annee,
    extract(quarter from jour)::int                                        as trimestre,
    extract(month from jour)::int                                          as mois,
    (array['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
           'septembre', 'octobre', 'novembre', 'décembre'])[extract(month from jour)::int] as libelle_mois,
    to_char(jour, 'YYYY-MM')                                               as annee_mois,
    extract(isodow from jour)::int                                         as jour_semaine,
    (array['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche'])[extract(isodow from jour)::int] as libelle_jour,
    extract(isodow from jour) >= 6                                         as est_weekend,
    extract(week from jour)::int                                           as semaine_iso
from jours
