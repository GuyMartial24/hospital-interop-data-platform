# Pseudonymisation : règles, choix et limites

Implémentation : [interop/pseudonymisation.py](../interop/pseudonymisation.py). Tests : [tests/test_pseudonymisation.py](../tests/test_pseudonymisation.py).

## Où passe la frontière

```mermaid
flowchart LR
    subgraph Z1["Zone d'interopérabilité (accès restreint)"]
        GAM["GAM"] --> L["Récepteur MLLP"] --> B[("Bronze<br/>messages HL7 bruts<br/>données identifiantes")]
    end
    subgraph Z2["Zone pseudonymisée (entrepôt, pilotage)"]
        F["HAPI FHIR"] --> S[("Silver OMOP")] --> G[("Gold")] --> M["Tableaux de bord"]
    end
    B -- "routeur : HMAC-SHA256<br/>+ suppression des identités" --> F
```

Les données identifiantes ne quittent jamais la couche bronze. La pseudonymisation a lieu dans le routeur, avant la conversion FHIR. Le code ne prévoit aucun chemin qui enverrait des données en clair au serveur FHIR : la fonction de conversion exige un pseudonymiseur, et le routeur refuse de démarrer sans clé valide.

## Règles appliquées

| Donnée | Traitement | Raison |
|---|---|---|
| IPP (PID-3) | HMAC-SHA256 avec clé secrète, 128 bits | suivre un patient d'un séjour à l'autre sans connaître son identité |
| Numéro de séjour (PV1-19) | HMAC-SHA256, autre domaine que l'IPP | ce numéro permet de retrouver le dossier dans le SIH |
| Nom, prénom | supprimés | identifiants directs |
| Adresse, ville | supprimées | identifiants indirects forts |
| Code postal | 3 premiers caractères | conserver une zone géographique (recrutement, bassin de population) |
| Date de naissance | année et mois | l'âge suffit au pilotage et à OMOP (`year_of_birth`, `month_of_birth`) |
| Sexe, UF, dates de séjour, modes d'entrée et de sortie | conservés | indispensables aux indicateurs (DMS, occupation, flux) |

Les ressources pseudonymisées portent l'étiquette de sécurité FHIR `PSEUDED` (`meta.security`). Le système de leurs identifiants indique la version de la clé (`.../ipp-pseudo/v1`).

## Pourquoi un HMAC et pas un hachage simple

Un IPP n'a que quelques millions de valeurs possibles. Avec un SHA-256 simple, n'importe qui pourrait calculer l'empreinte de chaque IPP et retrouver la correspondance en quelques secondes. Le HMAC fait intervenir une clé secrète : sans elle, impossible de recalculer un pseudonyme. Le préfixe de domaine (`ipp:`, `nda:`) évite qu'un IPP et un numéro de séjour de même valeur donnent le même pseudonyme.

## Gestion de la clé

- **Stockage.** La clé est lue dans la variable `PSEUDO_CLE`, fournie par le fichier `.env`. Elle n'est jamais écrite dans le code ni versionnée. `scripts/initialiser_env.py` la génère aléatoirement, avec 48 octets d'entropie.
- **Contrôle au démarrage.** Le routeur refuse de démarrer sans clé, ou avec une clé de moins de 32 octets.
- **Journaux.** La clé n'apparaît jamais dans les journaux : la représentation de l'objet ne la contient pas.
- **Rotation.** On change `PSEUDO_CLE` et `PSEUDO_VERSION`, puis on lance `make rejeu-fhir`. La chaîne aval est reconstruite depuis bronze, sans rien redemander au logiciel émetteur.
- **En production.** La clé serait gérée dans un coffre-fort de secrets (HashiCorp Vault, ou HSM pour un hébergeur HDS), avec un accès journalisé et un double contrôle.

## Ce que ce n'est pas : une anonymisation

Au sens du RGPD (considérant 26 et avis du G29 de 2014 sur les techniques d'anonymisation), il s'agit d'une **pseudonymisation**. Le détenteur de la clé et de la couche bronze peut ré-identifier les personnes. Les données restent donc des données de santé à caractère personnel, soumises au RGPD, et à l'hébergement HDS en production.

Risques résiduels connus :

- **Dates de séjour exactes.** Croisées avec le sexe, le mois de naissance et la zone postale, elles peuvent rendre un séjour unique, donc ré-identifiable par quelqu'un qui connaît la personne. En production, on pourrait décaler les dates par patient d'un nombre de jours aléatoire. On pourrait aussi restreindre la granularité dans les jeux de données exportés.
- **Petits effectifs.** Un tableau de bord qui croise trop de dimensions peut isoler une personne. La couche gold pourra appliquer un seuil de diffusion, par exemple masquer les cellules de moins de 5 séjours, comme le pratique le Health Data Hub.
- **Accès à bronze.** La protection repose sur la séparation des droits : la zone d'interopérabilité (bronze et clé) doit rester inaccessible aux utilisateurs de l'entrepôt. Dans cette démonstration, tout tourne dans un seul PostgreSQL. En production, on utiliserait des bases et des rôles distincts, et on journaliserait les accès.

## Pour aller plus loin en production

- Utiliser l'INS (Identifiant National de Santé) comme identifiant source, et un service de pseudonymisation central partagé entre les applications.
- Réaliser une analyse d'impact (AIPD) avant la mise en production de l'entrepôt, et l'inscrire au registre des traitements.
- Mesurer le risque de ré-identification (k-anonymat) sur les jeux de données exportés pour la recherche.
