-- Fait occupation : une ligne par jour et par service.
--   patients_presents_minuit : recensement à minuit (convention des statistiques hospitalières)
--   journees                 : temps de présence cumulé dans la journée, en jours
--   taux_occupation          : patients présents à minuit / lits installés

with jours as (
    select date_key, date from {{ ref('dim_date') }}
),

services as (
    select service_key, code_uf, lits, valide_du, valide_au from {{ ref('dim_service') }}
),

sejours as (
    -- Rattachement par code UF : un séjour à cheval sur une réorganisation compte,
    -- chaque jour, dans la version du service en vigueur ce jour-là
    select
        ds.code_uf,
        f.date_heure_entree                                                         as entree,
        coalesce(f.date_heure_sortie, now() at time zone '{{ var("fuseau") }}')    as sortie,
        f.date_heure_sortie is null                                                 as en_cours
    from {{ ref('fct_sejours') }} as f
    join {{ ref('dim_service') }} as ds on ds.service_key = f.service_key
),

grille as (
    -- Un jour donné, chaque UF est décrite par la version du référentiel en vigueur ce jour-là
    select j.date_key, j.date, s.service_key, s.code_uf, s.lits
    from jours as j
    join services as s
      on j.date >= s.valide_du::date and j.date < s.valide_au::date
)

select
    g.date_key,
    g.service_key,
    g.lits,
    count(*) filter (where se.entree::date = g.date)                                    as admissions,
    count(*) filter (where not se.en_cours and se.sortie::date = g.date)                as sorties,
    count(*) filter (where se.entree < g.date + 1 and se.sortie >= g.date + 1)          as patients_presents_minuit,
    round(coalesce(sum(
        extract(epoch from (least(se.sortie, g.date + 1) - greatest(se.entree, g.date::timestamp)))
    ) filter (where se.entree < g.date + 1 and se.sortie > g.date), 0)::numeric / 86400, 2) as journees,
    round(
        count(*) filter (where se.entree < g.date + 1 and se.sortie >= g.date + 1)::numeric
        / nullif(g.lits, 0), 3
    )                                                                                    as taux_occupation
from grille as g
left join sejours as se
    on se.code_uf = g.code_uf
   and se.entree < g.date + 1
   and se.sortie >= g.date
group by g.date_key, g.service_key, g.lits
