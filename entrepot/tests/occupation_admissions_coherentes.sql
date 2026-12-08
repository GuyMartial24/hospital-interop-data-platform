-- Les admissions comptées dans l'occupation journalière égalent le nombre de séjours.
with a as (select sum(admissions) as n from {{ ref('fct_occupation_lits_jour') }}),
     s as (select count(*) as n from {{ ref('fct_sejours') }})
select a.n as admissions_occupation, s.n as sejours
from a, s
where a.n <> s.n
