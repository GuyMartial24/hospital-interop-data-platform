-- Admissions des dernières 24 heures (urgences et hospitalisations)
select count(*) as "Admissions sur 24 h"
from gold.fct_sejours
where date_heure_entree >= (now() at time zone 'Europe/Paris') - interval '24 hours'
