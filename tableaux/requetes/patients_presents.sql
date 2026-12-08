-- Patients actuellement présents : séjours ouverts (admission reçue, sortie non encore reçue)
select count(*) as "Patients présents"
from gold.fct_sejours
where en_cours
