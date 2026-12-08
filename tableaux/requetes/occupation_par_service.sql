-- Taux d'occupation par service sur les 30 derniers jours (au-delà de 100 % : lits supplémentaires)
select
    s.libelle_uf                                                                    as "Service",
    round(100.0 * sum(o.patients_presents_minuit) / nullif(sum(o.lits), 0), 1)     as "Taux d'occupation (%)"
from gold.fct_occupation_lits_jour as o
join gold.dim_service as s on s.service_key = o.service_key
join gold.dim_date as d on d.date_key = o.date_key
where d.date >= (now() at time zone 'Europe/Paris')::date - 30
  and d.date < (now() at time zone 'Europe/Paris')::date
group by s.libelle_uf
order by 2 desc
