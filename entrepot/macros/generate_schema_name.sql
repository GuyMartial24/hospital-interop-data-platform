{#
  Utilise le nom de schéma déclaré (silver, gold) tel quel, au lieu du
  comportement par défaut de dbt qui le préfixe par le schéma de la cible
  (silver_gold...). Les couches du médaillon gardent ainsi des noms lisibles.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name | trim if custom_schema_name else target.schema }}
{%- endmacro %}
