# Glossaire métier de la couche gold (modèle en étoile du pilotage hospitalier)

Données synthétiques et pseudonymisées d'un hôpital fictif. Dialecte : PostgreSQL. Toutes les tables sont dans le schéma `gold`.

## Tables

- `gold.fct_sejours` : une ligne par séjour (passage aux urgences ou hospitalisation).
  - `type_sejour` : 'Urgences' ou 'Hospitalisation'.
  - `date_heure_entree`, `date_heure_sortie` : heure locale (Europe/Paris). `date_heure_sortie` vaut l'instant présent pour un séjour en cours.
  - `en_cours` : vrai si le patient est encore présent (pas de sortie reçue).
  - `duree_jours`, `duree_heures`, `nb_nuits` : durée du séjour.
  - `age_admission` (années), `tranche_age` ('0-17 ans', '18-39 ans', '40-59 ans', '60-74 ans', '75 ans et plus').
  - `deces` : sortie par décès. `venu_des_urgences` : hospitalisation précédée d'un passage aux urgences de moins de 24 h.
  - Clés : `patient_key` -> `dim_patient`, `service_key` -> `dim_service`, `date_entree_key` et `date_sortie_key` -> `dim_date.date_key` (entier AAAAMMJJ), `mode_entree_code` -> `dim_mode_entree`, `mode_sortie_code` -> `dim_mode_sortie`.
- `gold.fct_occupation_lits_jour` : une ligne par jour et par service. `admissions`, `sorties`, `patients_presents_minuit`, `journees`, `lits`, `taux_occupation` (fraction : 0,85 = 85 %). Clés `date_key`, `service_key`.
- `gold.dim_service` : unités fonctionnelles (`code_uf`, `libelle_uf`) et pôles (`code_pole`, `libelle_pole`), `lits` installés. Historisée (SCD2) : `valide_du`, `valide_au`, `est_courant`.
- `gold.dim_patient` : `sexe` ('Homme', 'Femme'), `annee_naissance`, `patient_pseudo` (pseudonyme). Aucun nom ni adresse.
- `gold.dim_date` : `date`, `annee`, `mois`, `libelle_mois`, `annee_mois` ('AAAA-MM'), `trimestre`, `jour_semaine` (1 = lundi), `libelle_jour`, `est_weekend`, `semaine_iso`.
- `gold.dim_mode_entree` : `mode_entree` ('Urgence', 'Programmée', 'Accouchement'), `est_non_programme`.
- `gold.dim_mode_sortie` : `mode_sortie` ('Retour à domicile', 'Transfert vers un autre établissement', 'Décès', 'Séjour en cours').

## Définitions des indicateurs

- **Admissions** : nombre de séjours par date d'entrée.
- **DMS (durée moyenne de séjour)** : moyenne de `duree_jours` des hospitalisations terminées (`type_sejour = 'Hospitalisation'` et `not en_cours`), arrondie à 1 décimale.
- **Taux d'occupation** : `sum(patients_presents_minuit) / sum(lits)` sur `fct_occupation_lits_jour`, exprimé en pourcentage. Exclure la journée en cours (son recensement de minuit n'a pas eu lieu).
- **Patients présents** : séjours `en_cours`.
- **Service ou pôle d'un séjour** : joindre `fct_sejours.service_key = dim_service.service_key` (version en vigueur à l'admission). Pour regrouper par service actuel, joindre ensuite sur `code_uf` avec `est_courant`.

## Règles

- La date du jour se calcule avec `(now() at time zone 'Europe/Paris')::date`.
- Joindre les dates par `date_key` vers `dim_date`, plutôt que de convertir les horodatages.
- Nommer les colonnes du résultat en français, lisibles (alias entre guillemets doubles).
- Trier le résultat de façon utile (chronologique ou décroissant sur la mesure).
