-- Aucune durée de séjour négative.
select sejour_key, duree_heures
from {{ ref('fct_sejours') }}
where duree_heures < 0
