# hospital-interop-data-platform

Plateforme d'interopérabilité hospitalière de bout en bout : messages HL7 v2 (MLLP/ACK) → FHIR R4 → pseudonymisation RGPD → entrepôt OMOP CDM (dbt) → orchestration Airflow → tableaux de bord. 100 % données synthétiques (Synthea), lancement en une commande avec Docker Compose.

> Projet en construction. Étape 1 (réception HL7 v2 et acquittements) terminée.

## Architecture cible

```mermaid
flowchart LR
    GAM["Logiciel de GAM<br/>(simulé, patients Synthea)"] -- "ADT^A01 / A03<br/>HL7 v2.5 sur MLLP" --> L["Récepteur MLLP<br/>(Python asyncio)"]
    L -- ACK AA / AE / AR --> GAM
    L --> B[("Bronze<br/>messages bruts, immuables")]
    B --> R["Routeur<br/>HL7 v2 → FHIR R4<br/>pseudonymisation HMAC"]
    R --> F["Serveur HAPI FHIR"]
    F --> S[("Silver<br/>OMOP CDM")]
    S --> G[("Gold<br/>modèle en étoile")]
    G --> M["Tableaux de bord<br/>Metabase"]
    A["Airflow"] -. orchestre .-> R & S & G
```

| Étape | Contenu | État |
|---|---|---|
| 1 | Réception HL7 v2 sur MLLP, acquittements, traçabilité en bronze | fait |
| 2 | Conversion HL7 v2 → FHIR R4 (Patient, Encounter) vers HAPI FHIR | à venir |
| 3 | Pseudonymisation HMAC-SHA256, clé hors du code | à venir |
| 4 | Entrepôt dbt en médaillon : OMOP CDM (silver) et étoile (gold), tests | à venir |
| 5 | Orchestration Airflow | à venir |
| 6 | Tableaux de bord Metabase | à venir |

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

## Démarrage

Prérequis : Docker et Python 3.12.

```bash
python scripts/initialiser_env.py          # crée .env avec des secrets aléatoires
docker compose up -d --build --wait        # PostgreSQL et récepteur MLLP
docker compose run --rm emetteur historique  # rejoue 12 mois de séjours (A01 et A03)
docker compose run --rm emetteur erreurs     # montre les acquittements AE et AR
docker compose run --rm emetteur admission --nombre 3   # admissions en direct
docker compose logs -f mllp-listener       # suivre les ACK en direct
```

Sous Linux ou macOS, le `Makefile` propose les mêmes commandes (`make demo`, `make admission`, `make erreurs`, `make logs`).

Développement :

```bash
python -m venv .venv && .venv/Scripts/activate     # ou source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q                                 # tests
ruff check . && ruff format --check .               # PEP 8 et PEP 257
python scripts/verifier_docstrings.py               # une docstring par fonction
```

## Données

Les patients et séjours viennent de [Synthea](https://github.com/synthetichealth/synthea), un générateur de dossiers de santé **entièrement synthétiques**. Aucune donnée réelle n'est utilisée. Le script [scripts/preparer_donnees.py](scripts/preparer_donnees.py) ne garde que les passages aux urgences et les hospitalisations des 12 derniers mois. Il les affecte aux unités fonctionnelles d'un hôpital fictif ([data/referentiels/unites_fonctionnelles.csv](data/referentiels/unites_fonctionnelles.csv)).

## Contenu du dépôt

| Chemin | Rôle |
|---|---|
| [interop/mllp.py](interop/mllp.py) | encadrement MLLP des messages sur TCP |
| [interop/hl7v2.py](interop/hl7v2.py) | construction et validation des ADT, construction des ACK |
| [interop/listener.py](interop/listener.py) | récepteur MLLP : validation, écriture en bronze, ACK |
| [interop/emetteur.py](interop/emetteur.py) | simulateur du logiciel de GAM (historique, direct, erreurs) |
| [infra/postgres/init/](infra/postgres/init/) | schéma bronze |
| [tests/](tests/) | tests unitaires et tests du récepteur sur un vrai socket |
