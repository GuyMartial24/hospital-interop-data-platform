-- Dimension service (UF et pôle), historisée en SCD2 à partir du snapshot.
-- La première version d'une UF est réputée valide depuis toujours : les séjours
-- antérieurs à la mise en place de l'historisation s'y rattachent.

with versions as (
    select
        *,
        row_number() over (partition by code_uf order by dbt_valid_from) as rang
    from {{ ref('snap_unites_fonctionnelles') }}
)

select
    md5(code_uf || '|' || dbt_valid_from::text)                            as service_key,
    code_uf,
    libelle_uf,
    code_pole,
    libelle_pole,
    lits,
    case when rang = 1 then timestamp '1900-01-01' else dbt_valid_from end as valide_du,
    coalesce(dbt_valid_to, timestamp '9999-12-31')                        as valide_au,
    dbt_valid_to is null                                                   as est_courant
from versions
