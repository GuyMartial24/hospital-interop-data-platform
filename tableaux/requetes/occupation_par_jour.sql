-- Taux d'occupation de l'établissement, jour par jour, sur 90 jours.
-- La journée en cours est exclue : son recensement de minuit n'a pas encore eu lieu.
select
    d.date                                                                          as "Jour",
    round(100.0 * sum(o.patients_presents_minuit) / nullif(sum(o.lits), 0), 1)     as "Taux d'occupation (%)"
from gold.fct_occupation_lits_jour as o
join gold.dim_date as d on d.date_key = o.date_key
where d.date >= (now() at time zone 'Europe/Paris')::date - 90
  and d.date < (now() at time zone 'Europe/Paris')::date
group by d.date
order by d.date
