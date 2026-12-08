-- Taux d'occupation moyen des 30 derniers jours : patients présents à minuit / lits installés
select round(100.0 * sum(o.patients_presents_minuit) / nullif(sum(o.lits), 0), 1) as "Taux d'occupation (%)"
from gold.fct_occupation_lits_jour as o
join gold.dim_date as d on d.date_key = o.date_key
where d.date >= (now() at time zone 'Europe/Paris')::date - 30
  and d.date < (now() at time zone 'Europe/Paris')::date
