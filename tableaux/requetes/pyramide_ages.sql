-- Pyramide des âges des patients hospitalisés (âge à la dernière admission, par tranche de 10 ans).
-- Les hommes sont comptés en négatif pour s'afficher à gauche de l'axe.
with patients as (
    select distinct on (f.patient_key)
        f.patient_key,
        p.sexe,
        least(f.age_admission / 10 * 10, 90) as tranche
    from gold.fct_sejours as f
    join gold.dim_patient as p on p.patient_key = f.patient_key
    where f.type_sejour = 'Hospitalisation'
      and p.sexe in ('Homme', 'Femme')
    order by f.patient_key, f.date_heure_entree desc
)
select
    case when tranche = 90 then '90 ans et plus'
         else tranche || '-' || (tranche + 9) || ' ans' end                         as "Tranche d'âge",
    sexe                                                                            as "Sexe",
    case when sexe = 'Homme' then -count(*) else count(*) end                       as "Patients"
from patients
group by tranche, sexe
order by tranche desc, sexe
