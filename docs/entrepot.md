# Entrepôt de données : architecture médaillon, OMOP et modèle en étoile

Projet dbt : [entrepot/](../entrepot/). Tous les modèles s'exécutent avec le rôle PostgreSQL `entrepot`. Ce rôle n'a **aucun droit** sur le schéma `bronze`, qui contient les messages HL7 identifiants : la séparation des zones est appliquée par la base elle-même ([infra/postgres/init/20_entrepot.sh](../infra/postgres/init/20_entrepot.sh)).

## Les couches

| Couche | Schéma | Contenu | Pour qui |
|---|---|---|---|
| Bronze HL7 | `bronze` | messages HL7 v2 bruts, identifiants, immuables | zone d'interopérabilité (EAI) uniquement |
| Bronze FHIR | `bronze_fhir` | ressources FHIR R4 pseudonymisées, en JSON, dernière version | entrée de l'entrepôt |
| Silver | `silver` | staging typé (`stg_fhir__*`) et **OMOP CDM 5.4** (`person`, `visit_occurrence`, `care_site`, `death`) | interopérabilité, recherche, échanges (EDS, Health Data Hub) |
| Gold | `gold` | **modèle en étoile** (`dim_*`, `fct_*`) | pilotage : direction, pôles, tableaux de bord |
| Snapshots | `snapshots` | historique SCD2 du référentiel des UF | alimente `dim_service` |

> OMOP pour l'interopérabilité et la recherche, l'étoile pour le pilotage. Ce sont deux besoins, donc deux modèles, alimentés par la même chaîne tracée.

## Silver : OMOP CDM 5.4

| Table OMOP | Source | Points notables |
|---|---|---|
| `person` | Patient FHIR | `person_id` dérivé du pseudonyme (stable d'un chargement à l'autre) ; année et mois de naissance seulement ; race et ethnicité à 0 (collecte encadrée en France) |
| `visit_occurrence` | Encounter FHIR | 9201 *Inpatient Visit*, 9203 *Emergency Room Visit* ; provenance et destination ; `preceding_visit_occurrence_id` pour chaîner urgences puis hospitalisation |
| `care_site` | référentiel des UF | une ligne par unité fonctionnelle |
| `death` | Encounter avec sortie « décès » | date du décès = date de sortie |

Les correspondances vers les concepts standards OMOP sont dans [entrepot/seeds/correspondances_omop.csv](../entrepot/seeds/correspondances_omop.csv). Un code sans concept standard reçoit 0, et sa valeur source reste conservée. En production, on chargerait les vocabulaires complets depuis Athena.

## Gold : modèle en étoile

```mermaid
erDiagram
    fct_sejours }o--|| dim_patient : patient_key
    fct_sejours }o--|| dim_service : service_key
    fct_sejours }o--|| dim_date : date_entree_key
    fct_sejours }o--|| dim_mode_entree : mode_entree_code
    fct_sejours }o--|| dim_mode_sortie : mode_sortie_code
    fct_occupation_lits_jour }o--|| dim_date : date_key
    fct_occupation_lits_jour }o--|| dim_service : service_key

    fct_sejours {
        bigint sejour_key
        numeric duree_jours
        int age_admission
        text tranche_age
        bool venu_des_urgences
        bool en_cours
        bool deces
    }
    fct_occupation_lits_jour {
        int admissions
        int sorties
        int patients_presents_minuit
        numeric journees
        numeric taux_occupation
    }
    dim_service {
        text code_uf
        text libelle_pole
        int lits
        timestamp valide_du
        timestamp valide_au
    }
```

- **`fct_sejours`** : une ligne par séjour. On y trouve la durée en heures, en jours et en nuits, l'âge à l'admission et sa tranche, la venue par les urgences dans les 24 heures, le décès et le statut en cours.
- **`fct_occupation_lits_jour`** : une ligne par jour et par UF. On y trouve les admissions, les sorties, les patients présents à minuit (convention des statistiques hospitalières), les journées et le taux d'occupation.
- **`dim_service`** : historisée en **SCD2** grâce au snapshot dbt. Après une réorganisation des pôles, chaque séjour reste rattaché au pôle en vigueur à sa date d'admission. Pour le démontrer, on modifie le pôle d'une UF dans `data/referentiels/unites_fonctionnelles.csv`, puis on lance `dbt build`. `dim_service` contient alors deux versions de l'UF, avec leurs dates de validité.
- **Toutes les dates** sont exprimées en heure locale de l'établissement (Europe/Paris).

## Tests (91)

- **Sur chaque couche** : unicité et non-nullité des clés, intégrité référentielle entre couches, valeurs autorisées (statuts, classes, concepts OMOP).
- **Conformité RGPD** : chaque Patient doit porter l'étiquette `PSEUDED`, et aucun nom ni ligne d'adresse ne doit atteindre l'entrepôt.
- **Cohérence métier** : aucune visite ne se termine avant d'avoir commencé ; aucune durée n'est négative ; chaque séjour FHIR a sa visite OMOP ; les admissions de l'occupation journalière égalent le nombre de séjours.

## Lancer l'entrepôt

```bash
docker compose run --rm extraction        # FHIR -> bronze_fhir (incrémental)
cd entrepot
set -a && . ../.env && set +a              # mot de passe du rôle entrepot
dbt build --profiles-dir .                 # seeds, snapshot, modèles et tests
```

## Limites et pistes

- **Modèles reconstruits à chaque exécution.** Les modèles sont des tables recalculées en entier, ce qui convient à quelques milliers de séjours. En production, les faits seraient incrémentaux (`materialized: incremental`).
- **Vocabulaires OMOP partiels.** Seuls quelques concepts sont chargés. Les diagnostics et actes (CIM-10, CCAM), absents des flux ADT, viendraient d'autres flux (PMSI, HL7 ORU, FHIR Condition et Procedure).
- **Date de fin des séjours en cours.** OMOP exige une date de fin. Pour un séjour en cours, on retient la date de l'extraction ; le statut « en cours » reste porté par la couche gold.
