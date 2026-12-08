{#
  Identifiant entier stable pour les tables OMOP (person_id, visit_occurrence_id),
  dérivé d'un pseudonyme : les 60 premiers bits de son empreinte MD5.
  Stable d'un chargement à l'autre, contrairement aux identifiants techniques
  du serveur FHIR, qui changent si le serveur est reconstruit.
#}
{% macro id_omop(colonne) -%}
    ('x' || substr(md5({{ colonne }}), 1, 15))::bit(60)::bigint
{%- endmacro %}
