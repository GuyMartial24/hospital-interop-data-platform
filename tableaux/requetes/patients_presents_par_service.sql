-- Patients présents par service en ce moment, avec la capacité en lits dans le libellé.
-- Rattachement par code UF : un séjour ouvert avant une réorganisation compte dans le service actuel.
select
    s.libelle_uf || ' (' || s.lits || case when s.lits > 1 then ' lits)' else ' lit)' end as "Service",
    count(f.sejour_key)                         as "Patients présents"
from gold.dim_service as s
left join gold.dim_service as s_admission on s_admission.code_uf = s.code_uf
left join gold.fct_sejours as f
    on f.service_key = s_admission.service_key
   and f.en_cours
where s.est_courant
group by s.libelle_uf, s.lits
order by 2 desc, 1
