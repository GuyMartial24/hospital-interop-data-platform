-- Durée moyenne de séjour par service, séjours terminés
select
    s.libelle_uf                    as "Service",
    round(avg(f.duree_jours), 1)    as "DMS (jours)"
from gold.fct_sejours as f
join gold.dim_service as s on s.service_key = f.service_key
where not f.en_cours
group by s.libelle_uf
order by 2 desc
