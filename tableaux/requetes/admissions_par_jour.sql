-- Admissions par jour sur 90 jours, urgences et hospitalisations séparées.
-- Le produit cartésien jours x types garde les jours sans admission (valeur 0).
with types as (
    select unnest(array['Hospitalisation', 'Urgences']) as type_sejour
)
select
    d.date                  as "Jour",
    t.type_sejour           as "Type",
    count(f.sejour_key)     as "Admissions"
from gold.dim_date as d
cross join types as t
left join gold.fct_sejours as f
    on f.date_entree_key = d.date_key
   and f.type_sejour = t.type_sejour
where d.date >= (now() at time zone 'Europe/Paris')::date - 90
group by d.date, t.type_sejour
order by d.date, t.type_sejour
