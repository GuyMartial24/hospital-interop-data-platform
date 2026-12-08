-- Durée moyenne de séjour des hospitalisations terminées (hors passages aux urgences)
select round(avg(duree_jours), 1) as "DMS (jours)"
from gold.fct_sejours
where type_sejour = 'Hospitalisation'
  and not en_cours
