-- Admissions par mois et par pôle (pôle en vigueur à la date d'admission, SCD2)
select
    d.annee_mois            as "Mois",
    s.libelle_pole          as "Pôle",
    count(*)                as "Admissions"
from gold.fct_sejours as f
join gold.dim_date as d on d.date_key = f.date_entree_key
join gold.dim_service as s on s.service_key = f.service_key
group by d.annee_mois, s.libelle_pole
order by d.annee_mois, s.libelle_pole
