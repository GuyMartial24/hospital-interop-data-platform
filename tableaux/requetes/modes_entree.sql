-- Hospitalisations par mode d'entrée (urgence, programmée, accouchement)
select
    coalesce(me.mode_entree, 'Non renseigné')  as "Mode d'entrée",
    count(*)                                   as "Hospitalisations"
from gold.fct_sejours as f
left join gold.dim_mode_entree as me on me.mode_entree_code = f.mode_entree_code
where f.type_sejour = 'Hospitalisation'
group by 1
order by 2 desc
