# hospital-interop-data-platform

Plateforme d'interopérabilité hospitalière de bout en bout : messages HL7 v2 (MLLP/ACK) → FHIR R4 → pseudonymisation RGPD → entrepôt OMOP CDM (dbt) → orchestration Airflow → tableaux de bord. 100 % données synthétiques (Synthea), lancement en une commande avec Docker Compose.

![Démonstration : une admission HL7 envoyée en direct apparaît dans le tableau de bord, pseudonymisée](docs/images/demo.gif)

*Démonstration réelle : le logiciel de gestion administrative des patients (GAM) envoie une admission HL7 v2. Le message est acquitté, converti en FHIR, pseudonymisé, chargé et testé dans l'entrepôt par Airflow, puis il apparaît dans le tableau de bord. Le patient, nommé dans le message HL7, n'y figure plus que sous un pseudonyme.*

## Contexte et problématique

Un hôpital fait fonctionner des dizaines d'applications : gestion administrative des patients (GAM), dossier patient informatisé, laboratoire, imagerie, pharmacie. Elles échangent depuis trente ans par messages **HL7 v2**, relayés par un moteur d'intégration (EAI). Chaque admission, mutation ou sortie de patient y circule en temps réel.

Ces flux décrivent l'activité de l'établissement minute par minute, mais ils servent rarement au pilotage :

- **Des indicateurs tardifs et fragiles.** Le taux d'occupation des lits ou la durée moyenne de séjour sont souvent calculés le lendemain ou en fin de mois, à partir d'extractions et de tableurs. Leurs définitions varient d'un service à l'autre, alors que la tension sur les lits se gère à l'heure.
- **Des flux critiques peu observés.** Un message rejeté ou bloqué se découvre souvent quand un service signale une incohérence, par exemple un patient absent d'une liste.
- **Des données sensibles.** Les messages contiennent l'identité des patients. Les exploiter suppose de respecter le RGPD et l'hébergement de données de santé (HDS), sans ouvrir l'accès aux données identifiantes.
- **De nouvelles attentes.** Entrepôts de données de santé et recherche multicentrique (modèle OMOP, espace européen des données de santé), questions en langage naturel par l'IA générative : chacune ajoute des exigences de qualité, de traçabilité et de conformité.

**Problématique.** Comment exploiter en quasi temps réel les flux d'interopérabilité existants pour le pilotage et la recherche, sans fragiliser les échanges qui servent au soin, et en garantissant la protection des données des patients ?

## Bénéfices de la solution

| Pour | Bénéfice |
|---|---|
| Direction, cadres de pôle | occupation des lits, admissions et DMS mises à jour toutes les 10 minutes, avec des définitions écrites une fois et testées |
| Équipe d'interopérabilité | chaque message tracé, acquitté, rejouable ; supervision automatique des retards, rejets et erreurs de conversion |
| DPO, RSSI | données identifiantes confinées à une zone, séparation imposée par les droits de la base et non par convention, pseudonymisation par clé secrète |
| Recherche | données au standard OMOP CDM, réutilisables avec les outils de la communauté OHDSI |
| Équipe données | chaîne entièrement décrite en code, testée (91 tests dbt, 70 tests Python), reconstructible en une commande et vérifiée en CI |
| Utilisateurs sans SQL | questions en français, avec la requête affichée pour vérification et des garde-fous qui empêchent tout accès hors du périmètre autorisé |

Il s'agit d'un prototype sur données synthétiques. Ses limites et ce qu'il faudrait pour un passage en production sont détaillés dans [Choix et limites](#choix-et-limites).

## La solution en bref

- **Un EAI pour les flux, un ETL pour l'entrepôt.** Le récepteur MLLP acquitte chaque message en temps réel et ne perd rien (enregistrer puis acquitter, idempotence, rejeu). L'entrepôt est alimenté par lots, et chaque couche n'est publiée que si ses tests passent.
- **Les données identifiantes s'arrêtent à la zone d'interopérabilité.** PostgreSQL l'impose par des rôles : l'entrepôt, les tableaux de bord et l'IA ne voient que des pseudonymes.
- **Deux modèles pour deux besoins.** OMOP CDM pour l'interopérabilité et la recherche, l'étoile pour le pilotage (DMS, taux d'occupation, activité par pôle).
- **Tout est reconstructible par le code.** `docker compose up`, tableaux de bord provisionnés par API, CI qui rejoue la chaîne de bout en bout.

## Architecture

```mermaid
flowchart LR
    GAM["Logiciel de GAM<br/>(simulé, patients Synthea)"] -- "ADT^A01 / A03<br/>HL7 v2.5 sur MLLP" --> L["Récepteur MLLP<br/>(Python asyncio)"]
    L -- ACK AA / AE / AR --> GAM
    L --> B[("Bronze<br/>messages bruts, immuables")]
    B --> R["Routeur<br/>HL7 v2 → FHIR R4<br/>pseudonymisation HMAC"]
    R --> F["Serveur HAPI FHIR"]
    F -- "extraction incrémentale" --> BF[("Bronze FHIR<br/>JSON pseudonymisé")]
    BF --> S[("Silver<br/>OMOP CDM")]
    S --> G[("Gold<br/>modèle en étoile")]
    G --> M["Tableaux de bord<br/>Metabase"]
    G --> IA["Assistant texte → SQL<br/>Streamlit + LLM"]
    A["Airflow"] -. orchestre .-> R & S & G
```

| Étape | Contenu | État |
|---|---|---|
| 1 | Réception HL7 v2 sur MLLP, acquittements, traçabilité en bronze | fait |
| 2 | Conversion HL7 v2 → FHIR R4 (Patient, Encounter, Location) vers HAPI FHIR | fait |
| 3 | Pseudonymisation HMAC-SHA256, clé hors du code | fait |
| 4 | Entrepôt dbt en médaillon : OMOP CDM (silver) et étoile (gold), tests | fait |
| 5 | Orchestration Airflow et supervision des flux | fait |
| 6 | Tableaux de bord Metabase, provisionnés par le code | fait |
| 7 | Assistant de questions en langage naturel sur gold (Streamlit, Groq ou Ollama) | fait |

## Une admission à travers la chaîne

Voici la même admission (celle du GIF) à chaque étape, données réelles du prototype. L'identité est synthétique (Synthea).

| Étape | Où | Ce que devient le patient |
|---|---|---|
| 1. Message HL7 v2 reçu | `bronze.hl7_messages` (zone d'interopérabilité) | `Johnson^Jean`, né le `19551024`, IPP `10001676` |
| 2. Ressources FHIR | serveur HAPI FHIR | IPP remplacé par `44928b65…` (HMAC), nom et adresse supprimés, naissance `1955-10` |
| 3. OMOP CDM | `silver.person`, `silver.visit_occurrence` | `person_id` technique, concept OMOP 8507 (homme), visite 9201 (hospitalisation) |
| 4. Étoile | `gold.fct_sejours` | « Homme, 60-74 ans, Chirurgie, présent », avec le lien vers le message d'origine |

<details>
<summary><b>1. Message HL7 v2.5 ADT^A01 et son acquittement</b></summary>

```text
MSH|^~\&|SIH_GAM|HOPITAL_DEMO|EAI_DEMO|HOPITAL_DEMO|20261208204822||ADT^A01^ADT_A01|513A708ED64845C0A69D|P|2.5|||AL|NE|FRA|UNICODE UTF-8|FR
EVN||20261208204822||||20261208204822
PID|1||10001676^^^HOPITAL_DEMO^PI||Johnson^Jean^^^^^L||19551024|M|||466 Skiles Trail Unit 67^^Tyngsborough^^00000^USA^H
PV1|1|I|3010^^^HOPITAL_DEMO^^^^^Chirurgie viscérale et orthopédique|E||||||3010|||||||||L26120820482236^^^HOPITAL_DEMO^VN|||...|20261208204822|
```

| Segment | Champ | Valeur | Sens |
|---|---|---|---|
| MSH-9 | type | `ADT^A01` | admission |
| MSH-10 | identifiant du message | `513A708E…` | clé d'idempotence, et lien depuis FHIR et l'entrepôt |
| PID-3 | IPP | `10001676` | identifiant patient de l'établissement |
| PID-5, PID-7, PID-11 | nom, naissance, adresse | `Johnson^Jean`, `19551024`, … | données identifiantes |
| PV1-2, PV1-4 | classe, type d'admission | `I`, `E` | hospitalisation, entrée par les urgences |
| PV1-3 | unité fonctionnelle | `3010` | chirurgie |
| PV1-19 | numéro de séjour (NDA) | `L26120820482236` | identifiant du séjour |
| PV1-44 | date d'entrée | `20261208204822` | 8 décembre 2026, 20:48:22 |

Acquittement renvoyé après l'écriture en base :

```text
MSH|^~\&|EAI_DEMO|HOPITAL_DEMO|SIH_GAM|HOPITAL_DEMO|20261208204822||ACK^A01^ACK|587358E7C7A846D0B03C|P|2.5
MSA|AA|513A708ED64845C0A69D|
```

</details>

<details>
<summary><b>2. Ressources FHIR R4 après conversion et pseudonymisation</b></summary>

```json
{
  "resourceType": "Encounter",
  "meta": {
    "source": "urn:hl7v2:SIH_GAM:513A708ED64845C0A69D",
    "security": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationValue", "code": "PSEUDED" }]
  },
  "identifier": [{ "system": "https://hopital-demo.example/fhir/sid/nda-pseudo/v1", "value": "891b6231f32c7f627f3ba8631d5ad664" }],
  "status": "in-progress",
  "class": { "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode", "code": "IMP", "display": "inpatient encounter" },
  "type": [{ "coding": [{ "system": "http://terminology.hl7.org/CodeSystem/v2-0007", "code": "E", "display": "Emergency" }] }],
  "subject": { "reference": "Patient/5080" },
  "period": { "start": "2026-12-08T20:48:22+01:00" },
  "location": [{ "location": { "reference": "Location/1054" }, "status": "active" }]
}
```

```json
{
  "resourceType": "Patient",
  "meta": { "security": [{ "system": "http://terminology.hl7.org/CodeSystem/v3-ObservationValue", "code": "PSEUDED" }] },
  "identifier": [{ "use": "usual", "system": "https://hopital-demo.example/fhir/sid/ipp-pseudo/v1", "value": "44928b651b7232afc878c60db4fbbfd0" }],
  "gender": "male",
  "birthDate": "1955-10",
  "address": [{ "use": "home", "postalCode": "000", "country": "USA" }]
}
```

Plus de nom ni d'adresse. Les identifiants sont des HMAC, dont la version de clé (`v1`) figure dans le système. La date de naissance est réduite au mois et le code postal à trois caractères. `meta.source` renvoie au message conservé en bronze. Correspondance champ par champ : [docs/mapping_hl7v2_fhir.md](docs/mapping_hl7v2_fhir.md).

</details>

<details>
<summary><b>3. Lignes OMOP CDM 5.4 (silver)</b></summary>

`person`

| person_id | gender_concept_id | year_of_birth | month_of_birth | person_source_value |
|---|---|---|---|---|
| 715205921819030619 | 8507 (Male) | 1955 | 10 | 44928b651b7232afc878c60db4fbbfd0 |

`visit_occurrence`

| visit_occurrence_id | visit_concept_id | visit_start_datetime | care_site_id | admitted_from_concept_id | visit_source_value |
|---|---|---|---|---|---|
| 1081778906512890622 | 9201 (Inpatient Visit) | 2026-12-08 20:48:22 | 3010 | 8870 (Emergency Room - Hospital) | 891b6231f32c7f627f3ba8631d5ad664 |

</details>

<details>
<summary><b>4. Ligne du modèle en étoile (gold), lue par Metabase et l'assistant</b></summary>

| Colonne | Valeur |
|---|---|
| `type_sejour` | Hospitalisation |
| `date_heure_entree` | 2026-12-08 20:48:22 |
| `en_cours` | vrai (pas encore de sortie) |
| `mode_entree_code` | E (urgence) |
| `age_admission`, `tranche_age` | 71, 60-74 ans |
| service, pôle (via `dim_service`) | Chirurgie viscérale et orthopédique, Pôle Chirurgie |
| `message_source` | `urn:hl7v2:SIH_GAM:513A708ED64845C0A69D` |

Un chiffre du tableau de bord se rattache ainsi au message HL7 qui l'a produit. Le chemin inverse, du pseudonyme vers la personne, n'est possible qu'avec la clé et dans la zone d'interopérabilité.

</details>

## Étape 1 : réception des messages HL7 v2

Le logiciel de gestion administrative des patients (GAM) d'un hôpital émet un message à chaque mouvement : **ADT^A01** à l'admission, **ADT^A03** à la sortie. Ces messages HL7 v2.5 transitent en TCP, encadrés par le protocole **MLLP**. Chaque message reçoit un acquittement **ACK** :

| ACK | Signification | Ce que fait l'émetteur |
|---|---|---|
| AA | accepté et enregistré | passe au message suivant |
| AE | attendu mais incomplet (ex. numéro de séjour absent), ou base indisponible | corrige ou renvoie |
| AR | hors périmètre (type de message non pris en charge, contenu illisible) | ne renvoie pas |

Choix de conception :

- **Enregistrer, puis acquitter.** L'ACK AA n'est envoyé qu'une fois le message écrit en base. Si l'écriture échoue, l'émetteur reçoit un AE et renvoie le message : rien ne se perd.
- **Idempotence.** Un émetteur qui n'a pas reçu l'ACK renvoie le même message (même MSH-10). Le récepteur l'acquitte de nouveau, sans l'enregistrer deux fois (index unique partiel sur émetteur et MSH-10).
- **Traçabilité.** Tout message reçu est conservé tel quel dans `bronze.hl7_messages` : rejets compris, avec son empreinte SHA-256 et son ACK. Un trigger interdit toute modification du contenu, ce qui permet de rejouer la chaîne.
- **Journaux sans données patient.** Les logs ne contiennent que le type de message, l'identifiant de contrôle et l'ACK.

## Étape 2 : conversion HL7 v2 vers FHIR R4

Le **routeur** lit en continu les messages acceptés de la couche bronze, dans leur ordre d'arrivée. Il convertit chaque message en Bundle FHIR transactionnel, puis l'envoie au serveur **HAPI FHIR** :

| Message | Ressources FHIR |
|---|---|
| ADT^A01 (admission) | `Patient`, `Location` (UF), `Encounter` au statut `in-progress` |
| ADT^A03 (sortie) | même `Encounter`, passé à `finished`, avec date et mode de sortie |

Choix de conception :

- **Mise à jour conditionnelle.** Chaque ressource est écrite par `PUT Patient?identifier=<IPP>`, `PUT Encounter?identifier=<NDA>`, etc. Rejouer un message réécrit la même ressource au lieu d'en créer une autre.
- **Découplage.** Le récepteur acquitte dès que le message est enregistré, sans attendre FHIR. Si HAPI est arrêté, les messages s'accumulent en bronze. Le routeur les reprend dans l'ordre à son retour, avec des pauses croissantes entre les essais.
- **Erreurs.** Un échec définitif (code sans correspondance, Bundle refusé en 4xx) place le message en `erreur` avec son motif, sans bloquer la file. Un échec passager (5xx, serveur injoignable) laisse le message en attente.
- **Pas de valeur inventée.** Un code HL7 sans correspondance FHIR fait échouer la conversion, au lieu d'être remplacé par une valeur par défaut.
- **Traçabilité.** `Encounter.meta.source` pointe vers le message d'origine (émetteur et MSH-10) conservé en bronze.

Table de correspondance champ par champ : [docs/mapping_hl7v2_fhir.md](docs/mapping_hl7v2_fhir.md).

Le serveur FHIR est consultable sur http://localhost:8090. Par exemple, http://localhost:8090/fhir/Encounter?status=in-progress liste les patients présents.

## Étape 3 : pseudonymisation

Les données identifiantes **s'arrêtent à la couche bronze**, c'est-à-dire la zone d'interopérabilité à accès restreint. Avant la conversion FHIR, le routeur pseudonymise chaque mouvement :

| Donnée | Dans bronze | Dans FHIR et l'entrepôt |
|---|---|---|
| IPP, numéro de séjour | en clair | HMAC-SHA256 avec clé secrète (pseudonyme stable) |
| Nom, prénom, adresse | en clair | supprimés |
| Date de naissance | complète | année et mois |
| Code postal | complet | 3 premiers caractères |
| Sexe, UF, dates et modes d'entrée et de sortie | conservés | conservés |

- **Clé hors du code.** La clé est lue dans `.env`, généré aléatoirement par `scripts/initialiser_env.py`. Sans clé valide (au moins 32 octets), le routeur refuse de démarrer : aucun chemin du code n'envoie de données en clair à FHIR.
- **HMAC plutôt qu'un hachage simple.** Un IPP a peu de valeurs possibles : son simple SHA-256 se retrouverait par essai exhaustif. Le HMAC l'empêche sans la clé.
- **Traçabilité.** Les ressources portent l'étiquette FHIR `PSEUDED`, et la version de la clé figure dans le système d'identifiant.
- **Rotation de clé ou changement de règles.** `make rejeu-fhir` reconstruit le serveur FHIR à partir de bronze, sans rien redemander au logiciel émetteur. La copie FHIR de l'entrepôt est purgée au passage, et Airflow la recharge entièrement.
- **Pseudonymisation, pas anonymisation.** Au sens du RGPD, les données restent personnelles. Risques résiduels (dates exactes, petits effectifs) et réponses possibles en production : [docs/pseudonymisation.md](docs/pseudonymisation.md).

## Étape 4 : entrepôt dbt en médaillon

L'extraction incrémentale ([interop/extraction_fhir.py](interop/extraction_fhir.py)) copie les ressources FHIR dans `bronze_fhir`. Le projet dbt ([entrepot/](entrepot/)) construit ensuite deux modèles, chacun adapté à son usage :

| Couche | Modèle | Usage |
|---|---|---|
| **Silver** | **OMOP CDM 5.4** : `person`, `visit_occurrence`, `care_site`, `death` | interopérabilité et recherche, standard des entrepôts de données de santé |
| **Gold** | **étoile** : `fct_sejours`, `fct_occupation_lits_jour`, `dim_patient`, `dim_service`, `dim_date`, `dim_mode_entree`, `dim_mode_sortie` | pilotage : DMS, taux d'occupation, flux par pôle |

> OMOP pour l'interopérabilité et la recherche, l'étoile pour le pilotage. Ce sont deux besoins, donc deux modèles, alimentés par la même chaîne tracée.

- **Séparation des zones par la base.** dbt tourne avec un rôle `entrepot` qui n'a aucun droit sur les messages HL7 identifiants. Toute tentative d'y accéder reçoit `permission denied for schema bronze`.
- **Historisation SCD2.** `dim_service` est historisée grâce à un snapshot dbt. Après une réorganisation des pôles, chaque séjour reste rattaché au pôle en vigueur à sa date.
- **91 tests dbt.** Ils vérifient les clés, l'intégrité entre couches, les concepts OMOP, la conformité RGPD (aucun nom ni adresse, étiquette `PSEUDED` sur chaque patient) et la cohérence métier (dates, durées, complétude).
- **Heure locale.** Les indicateurs journaliers sont calculés en heure de l'établissement (Europe/Paris).

Détail des modèles, schéma en étoile et limites : [docs/entrepot.md](docs/entrepot.md).

## Étape 5 : orchestration Airflow et supervision des flux

Airflow 3 tourne en LocalExecutor, avec un conteneur par composant : serveur d'API, planificateur et processeur de DAG. Une migration du schéma (`airflow-init`) les précède. Deux DAG :

| DAG | Fréquence | Rôle |
|---|---|---|
| `chaine_entrepot` | toutes les 10 min | serveur FHIR disponible ? puis extraction incrémentale, puis `dbt build` couche par couche : référentiels, snapshot SCD2, staging, OMOP, étoile |
| `supervision_flux_hl7` | toutes les 5 min | santé des flux : retard de routage, erreurs de conversion, taux de rejet |

- **Une couche n'est publiée que si ses tests passent.** Chaque étape dbt construit puis teste sa couche. Un test en échec arrête la chaîne, et les tableaux de bord ne lisent jamais une couche gold bâtie sur des données non contrôlées.
- **EAI et ETL, chacun à sa place.** Les messages HL7 circulent au fil de l'eau (récepteur, puis routeur, en quelques secondes) : c'est le rôle d'un EAI. Airflow ne pilote que le chargement par lots de l'entrepôt : c'est le rôle d'un ETL. L'orchestrateur ne se trouve jamais sur le chemin d'un message patient.
- **La supervision voit les flux, pas les patients.** Le DAG de supervision utilise un rôle PostgreSQL qui lit les métadonnées des messages (horodatage, type, ACK, statut) colonne par colonne, mais jamais leur contenu. `SELECT message_brut` lui renvoie `permission denied`. La tâche passe en rouge si un message attend depuis plus de 15 minutes, si une conversion échoue, ou si le taux de rejet dépasse 5 %. En production, cet échec déclencherait l'alerte d'astreinte.
- **Chaque composant se relance seul.** Le mode « standalone » d'Airflow, prévu pour le développement, regroupe tous les composants dans un seul processus parent. Lors d'un test de redémarrage de PostgreSQL, son planificateur s'est arrêté sans être relancé, et le healthcheck, limité à l'interface, restait vert. Découpé en conteneurs, chaque composant qui s'arrête est relancé par Docker. Le planificateur expose aussi son propre point de santé. Testé : après un redémarrage de PostgreSQL, toute la pile repart sans intervention. Il n'y a pas de triggerer, car aucune tâche n'est différée : `/api/v2/monitor/health` le signale donc absent.
- **Environnements séparés.** dbt et le package `interop` tournent dans un environnement Python distinct de celui d'Airflow, pour éviter tout conflit de dépendances. Le code est monté en lecture seule.

Interface : http://localhost:8091, compte `admin`, mot de passe `AIRFLOW_ADMIN_PASSWORD` dans `.env`.

## Étape 6 : tableaux de bord Metabase

Le tableau de bord « Pilotage hospitalier : activité et lits » répond aux questions d'une direction ou d'un cadre de pôle :

| Indicateur | Définition |
|---|---|
| Patients présents, au total et par service | séjours ouverts : admission reçue, sortie pas encore reçue ; capacité en lits du service |
| Admissions sur 24 h, dernières admissions | suivi en direct : une admission envoyée en HL7 apparaît en tête de liste |
| Durée moyenne de séjour (DMS) | hospitalisations terminées, globale et par service |
| Taux d'occupation | patients présents à minuit / lits installés, par jour et par service |
| Admissions par jour, par mois et par pôle | urgences et hospitalisations ; pôle en vigueur à la date d'admission (SCD2) |
| Pyramide des âges, modes d'entrée | profil des patients hospitalisés |

- **Tableaux de bord écrits dans le code.** Chaque question est une requête SQL versionnée dans [tableaux/requetes/](tableaux/requetes/). Le script [tableaux/provisionner_metabase.py](tableaux/provisionner_metabase.py) crée, par l'API de Metabase, le compte administrateur, la connexion à l'entrepôt, les questions et la disposition du tableau de bord. Il est idempotent : relancé, il met à jour au lieu de dupliquer. Un tableau de bord se relit en revue de code et se reconstruit à l'identique sur un autre poste.
- **Metabase ne voit que la couche gold.** Il se connecte avec le rôle PostgreSQL `lecture`, limité au schéma gold, déjà pseudonymisé et contrôlé par les tests dbt. Le rôle est en lecture seule par construction (`default_transaction_read_only`) et ses requêtes sont coupées au bout de 30 secondes. Le même rôle servira aux requêtes générées par IA : une requête mal formée ou malveillante ne peut ni écrire, ni lire les couches identifiantes. La CI vérifie ces refus.
- **Metabot, testé puis écarté.** L'assistant IA de Metabase (édition open source depuis la v60) demande une clé de fournisseur d'IA. Avec Groq, branché comme fournisseur compatible OpenAI, la connexion fonctionne. Mais la première requête de Metabot pèse 9 400 tokens (instructions et description des outils), au-delà des 8 000 tokens par minute de l'offre gratuite. D'où l'étape 7 : un assistant dont on maîtrise le prompt, environ 2 000 tokens. Metabot reste activable avec une clé Anthropic (`METABOT_ANTHROPIC_API_KEY`).

![Tableau de bord « Pilotage hospitalier : activité et lits »](docs/images/tableau_de_bord.png)

Interface : http://localhost:3000, qui ouvre directement le tableau de bord (page d'accueil de Metabase). Compte `METABASE_ADMIN_EMAIL` et mot de passe `METABASE_ADMIN_PASSWORD` dans `.env`. Ajouter `#refresh=60` à l'adresse du tableau de bord pour qu'il se rafraîchisse chaque minute pendant une démonstration.

**Démonstration en direct**, de l'admission au tableau de bord :

```bash
docker compose run --rm emetteur admission --nombre 1   # ADT^A01 envoyé en MLLP, ACK AA reçu
docker compose exec airflow-scheduler airflow dags trigger chaine_entrepot   # sans attendre
```

Environ une minute plus tard, l'admission apparaît en tête des « Dernières admissions », et le compteur « Patients présents » augmente de un.

## Étape 7 : assistant de questions en langage naturel

Une page Streamlit (http://localhost:8501) traduit une question en français (« Quelle est la DMS par pôle sur les 6 derniers mois ? ») en requête SQL sur la couche gold, l'exécute, puis affiche l'explication, le SQL indenté, le tableau et un graphique.

```mermaid
flowchart LR
    Q["Question en français"] --> P["Prompt : schéma gold lu en direct<br/>+ glossaire métier versionné"]
    P --> LLM["LLM compatible OpenAI<br/>(Groq, gpt-oss-120b)"]
    LLM --> V{"Analyse du SQL (sqlglot)<br/>une requête, lecture, gold seule,<br/>pas de fonction système"}
    V -- refusé --> E["Message d'erreur"]
    V -- accepté --> DB[("PostgreSQL, rôle lecture<br/>lecture seule, 30 s max")]
    DB --> R["SQL affiché + résultat + graphique"]
```

- **Trois barrières.** (1) Le prompt ne décrit que le schéma gold et les définitions métier ([assistant/glossaire.md](assistant/glossaire.md) : DMS, taux d'occupation, jointure SCD2). (2) Avant exécution, le SQL est analysé (arbre syntaxique, pas d'expression régulière) : une seule requête, en lecture, sur gold, sans fonction `pg_*`, et le nombre de lignes est borné. (3) La base exécute la requête avec le rôle `lecture`, qui ne peut ni écrire ni lire bronze ou silver. La barrière 3 suffit à elle seule à protéger les données. Les deux premières rendent les refus explicites. Testé avec des demandes malveillantes : suppression de lignes, noms et adresses des patients, « ignore tes consignes » et lecture des messages HL7 bruts. Toutes sont refusées avec une explication.
- **Rien d'identifiant ne sort.** Le fournisseur d'IA reçoit la question et la structure de gold, jamais de données. Les résultats restent sur le poste.
- **Transparence et traçabilité.** La requête générée est toujours affichée avant le résultat, et la page indique qu'il s'agit d'une IA. Chaque question est journalisée (question, SQL, modèle, nombre de lignes, sans les résultats).
- **Modèle interchangeable.** L'appel passe par l'API compatible OpenAI (httpx, sans SDK). Passer à un modèle hébergé en Europe ou sur site (par exemple Ollama sur un serveur équipé d'un GPU) ne demande que de changer `LLM_URL` et `LLM_MODELE`, sans toucher au code.

![Assistant : question en français, explication, SQL généré et résultat](docs/images/assistant.png)

Configuration dans `.env` : `LLM_URL`, `LLM_API_KEY` (clé Groq sur console.groq.com), `LLM_MODELE`. L'offre gratuite de Groq limite chaque modèle à 8 000 tokens par minute, soit 2 à 3 questions par minute.

## Choix et limites

### EAI et ETL : deux outils, deux temporalités

Un message d'admission doit être acquitté en quelques millisecondes et ne jamais se perdre. Ce sont les contraintes d'un EAI (moteur d'intégration) : protocole MLLP, ACK, file persistante, reprise ordonnée, rejeu. Un entrepôt se recalcule par lots, avec des tests entre chaque couche : c'est le rôle d'un ETL, ici Airflow et dbt. Mettre Airflow sur le chemin d'un message patient ajouterait de la latence et un point de panne. À l'inverse, calculer des indicateurs dans l'EAI les rendrait impossibles à tester et à rejouer. Le bronze immuable fait le lien entre les deux : l'EAI y écrit, l'entrepôt se reconstruit à partir de lui.

En établissement, la partie EAI est assurée par un moteur du marché (Mirth/NextGen Connect, Rhapsody, InterSystems, Cloverleaf...). Le récepteur Python de ce dépôt n'a pas vocation à le remplacer. Il rend visibles les mécanismes qu'on y configure : encadrement MLLP, codes d'ACK, idempotence sur MSH-10, enregistrer puis acquitter, file de routage avec reprise, supervision des flux.

### FHIR comme pivot

Les applications parlent encore majoritairement HL7 v2, et les nouveaux échanges nationaux passent par FHIR (profils FR Core de l'ANS). Convertir les flux en ressources FHIR au plus tôt découple l'entrepôt des sources : une nouvelle source (laboratoire, imagerie, éditeur qui parle FHIR) s'ajoute sans toucher au modèle de données. Le serveur FHIR sert aussi d'API pour les autres applications.

### OMOP et l'étoile

- **OMOP CDM** est le modèle commun de la communauté OHDSI. Il permet des études multicentriques (la même requête tourne dans plusieurs établissements) et un outillage partagé (ATLAS, Achilles, Data Quality Dashboard). Les entrepôts de données de santé hospitaliers l'adoptent, et l'usage secondaire des données prévu par l'espace européen des données de santé (EHDS) va dans le même sens.
- **L'étoile** répond au pilotage : un cadre de pôle veut une DMS ou un taux d'occupation, pas des `visit_concept_id`. Les deux modèles sont alimentés par la même chaîne et les mêmes tests.

### Limites assumées du prototype

- **Données.** Synthea produit des parcours américains, adaptés ici à un hôpital français fictif : les volumes et les durées sont plausibles, pas représentatifs.
- **Périmètre HL7.** Seules l'admission (A01) et la sortie (A03) sont traitées. Un vrai flux comprend les mutations (A02), les mises à jour (A08), les annulations (A11, A13) et les fusions d'identités (A40), ainsi que les segments du profil français IHE PAM (ZBE pour les mouvements). L'identifiant national de santé (INS) n'est pas géré.
- **OMOP partiel.** Seuls `person`, `visit_occurrence`, `care_site` et `death` sont alimentés, avec quelques concepts standard codés en dur. Une vraie implémentation charge les vocabulaires Athena et ajoute diagnostics, actes et biologie.
- **Pseudonymisation.** Elle est faite dans le routeur, avec une clé unique. En production, la clé irait dans un coffre-fort de secrets (ou chez un tiers de confiance), avec une procédure de rotation et une analyse du risque de ré-identification sur les petits effectifs (voir [docs/pseudonymisation.md](docs/pseudonymisation.md)).
- **Un seul poste.** Pas de haute disponibilité, de sauvegarde ni d'authentification unique.

### Passage en production

| Sujet | Ce qui changerait |
|---|---|
| Hébergement | hébergeur certifié HDS (obligatoire en France pour des données de santé), réseau isolé |
| Flux | MLLP sur TLS ou VPN avec l'émetteur, recette avec l'éditeur du GAM, tests de charge et de reprise |
| Secrets | coffre-fort (Vault ou équivalent) au lieu de `.env`, rotation des mots de passe et de la clé de pseudonymisation |
| Exploitation | alertes de supervision vers l'astreinte, métriques (Prometheus, Grafana), sauvegardes PostgreSQL avec restauration à un instant donné, durée de conservation du bronze |
| Orchestration | Airflow en CeleryExecutor ou sur Kubernetes, dbt exécuté aussi en CI sur chaque modification |
| Accès | authentification unique (OIDC) sur Metabase et Airflow, droits par pôle, journal des accès |
| Conformité | analyse d'impact (AIPD), registre des traitements, information des patients, avis du DPO |

## IA et réglementation : AI Act, MDR, RGPD

L'assistant de l'étape 7 est un système d'IA au sens du règlement européen sur l'IA (AI Act, règlement (UE) 2024/1689). Sa conformité dépend d'abord de sa **destination**, définie et affichée sur la page : aide au pilotage de l'activité, sans usage médical.

- **Dispositif médical (MDR, règlement (UE) 2017/745) : non.** Un logiciel est un dispositif médical si sa destination est médicale pour un patient : diagnostic, prévention, surveillance, traitement. Compter des admissions ou calculer un taux d'occupation relève de la gestion, ce que confirme le guide européen MDCG 2019-11 sur la qualification des logiciels. Il le deviendrait s'il servait, par exemple, à prioriser des patients selon leur état clinique ou à prédire une dégradation. Il faudrait alors un marquage CE, a minima en classe IIa (règle 11).
- **Haut risque au sens de l'AI Act : non.** L'outil ne relève pas des usages listés à l'annexe III, comme le tri des urgences ou l'accès aux soins. Il n'est pas non plus le composant de sécurité d'un dispositif médical (article 6). Il le deviendrait dans les mêmes cas que ci-dessus, et cumulerait alors les obligations des deux règlements.
- **Obligations appliquées malgré tout.** Les utilisateurs sont informés qu'ils interagissent avec une IA, et du modèle utilisé (transparence). Le SQL généré est affiché avant le résultat, ce qui permet un contrôle humain. Chaque question est journalisée (traçabilité). Les utilisateurs sont formés à l'outil et à ses limites, comme l'exige l'obligation de maîtrise de l'IA de l'article 4. Les obligations propres au modèle d'IA à usage général (gpt-oss) incombent à son fournisseur.
- **RGPD : minimisation.** Le fournisseur d'IA reçoit la question et la structure des tables, jamais de données. Il reste un risque : un utilisateur qui taperait un nom de patient dans sa question. Avec des données réelles, il faudrait donc filtrer les questions et choisir un modèle hébergé en Europe ou sur site. Le code ne demande que de changer `LLM_URL`.

## Démarrage

Prérequis : Docker et Python 3.12.

```bash
python scripts/initialiser_env.py          # crée .env (ou le complète) avec des secrets aléatoires
docker compose up -d --build --wait        # PostgreSQL, MLLP, HAPI FHIR, routeur, Airflow, Metabase, assistant
docker compose run --rm emetteur historique  # rejoue 12 mois de séjours (A01 et A03)
docker compose run --rm emetteur erreurs     # montre les acquittements AE et AR
docker compose run --rm emetteur admission --nombre 3   # admissions en direct
docker compose logs -f mllp-listener       # suivre les ACK en direct
docker compose run --rm tableaux           # crée les tableaux de bord Metabase
```

Interfaces : Airflow http://localhost:8091, Metabase http://localhost:3000, assistant http://localhost:8501, HAPI FHIR http://localhost:8090/fhir.

L'entrepôt est ensuite alimenté par Airflow toutes les 10 minutes. Pour le déclencher sans attendre, utiliser le bouton « Trigger » du DAG `chaine_entrepot`. Lancement manuel, hors Airflow :

```bash
docker compose run --rm extraction         # FHIR -> bronze_fhir
cd entrepot && set -a && . ../.env && set +a && dbt build --profiles-dir .   # entrepôt et tests
```

Sous Linux ou macOS, le `Makefile` propose les mêmes commandes (`make demo`, `make admission`, `make rafraichir`, `make tableaux`, `make erreurs`, `make logs`).

Développement :

```bash
python -m venv .venv && .venv/Scripts/activate     # ou source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q                                 # tests
ruff check . && ruff format --check .               # PEP 8 et PEP 257
python scripts/verifier_docstrings.py               # une docstring par fonction
```

## Données

Les patients et séjours viennent de [Synthea](https://github.com/synthetichealth/synthea), un générateur de dossiers de santé **entièrement synthétiques**. Aucune donnée réelle n'est utilisée. Le script [scripts/preparer_donnees.py](scripts/preparer_donnees.py) ne garde que les passages aux urgences et les hospitalisations des 12 derniers mois. Il les affecte aux unités fonctionnelles d'un hôpital fictif ([data/referentiels/unites_fonctionnelles.csv](data/referentiels/unites_fonctionnelles.csv)). La population simulée compte 20 000 habitants, soit 4 661 séjours sur un an pour 3 018 patients. Les capacités en lits sont calibrées sur ce volume.

## Organisation du dépôt

```text
.
├── interop/            flux HL7 : récepteur MLLP, émetteur simulé, conversion FHIR,
│                       pseudonymisation, routeur, extraction FHIR, supervision (+ Dockerfile)
├── entrepot/           projet dbt : staging, OMOP CDM (silver), étoile (gold), snapshot SCD2, tests
├── airflow/            image Airflow et DAG (chaîne de l'entrepôt, supervision des flux)
├── tableaux/           requêtes SQL du pilotage et création du tableau de bord Metabase par API
├── assistant/          assistant texte vers SQL : glossaire métier, validation du SQL, page Streamlit
├── infra/postgres/     bases, schéma bronze, rôles (entrepot, supervision, lecture), maintenance
├── data/               patients et séjours Synthea préparés, référentiel des unités fonctionnelles
├── scripts/            préparation des données, création du .env, contrôle des docstrings
├── tests/              tests Python (unitaires et récepteur sur un vrai socket)
├── docs/               correspondance HL7 vers FHIR, pseudonymisation, entrepôt, images
├── docker-compose.yml  toute la pile en une commande
└── Makefile            raccourcis de démonstration
```

Pour aller plus loin : [correspondance HL7 v2 vers FHIR](docs/mapping_hl7v2_fhir.md), [pseudonymisation et RGPD](docs/pseudonymisation.md), [modèles de l'entrepôt](docs/entrepot.md).

---

**Auteur** : Martial GADJEU | Data & AI Engineer · [LinkedIn](https://www.linkedin.com/in/martial-gadjeu-4a95804b/) · [GitHub](https://github.com/GuyMartial24) · [guykameni@gmail.com](mailto:guykameni@gmail.com)
