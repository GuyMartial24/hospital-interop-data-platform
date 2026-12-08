# Correspondance HL7 v2.5 ADT vers FHIR R4

Implémentation : [interop/fhir.py](../interop/fhir.py). Chaque message ADT^A01 ou ADT^A03 devient un Bundle FHIR de type `transaction`. Ce Bundle contient trois ressources, écrites en **mise à jour conditionnelle** sur leur identifiant métier (`PUT Patient?identifier=...`). Rejouer un message réécrit donc les mêmes ressources, sans créer de doublon.

> Ces tables décrivent la correspondance des champs. Avant l'envoi au serveur FHIR, chaque mouvement est **pseudonymisé** : IPP et numéro de séjour remplacés par un HMAC, nom et adresse supprimés, date de naissance réduite au mois. Voir [pseudonymisation.md](pseudonymisation.md).

## Patient

| HL7 v2 | Contenu | FHIR R4 |
|---|---|---|
| PID-3.1 | IPP (identifiant permanent du patient) | `Patient.identifier` (type `PI`, système `…/sid/ipp`) |
| PID-5.1 / PID-5.2 | nom, prénom | `Patient.name.family`, `Patient.name.given` |
| PID-7 | date de naissance | `Patient.birthDate` |
| PID-8 | sexe (M, F, O, U) | `Patient.gender` (male, female, other, unknown) |
| PID-11 | adresse | `Patient.address` (line, city, postalCode, country) |

## Location (unité fonctionnelle)

| HL7 v2 | Contenu | FHIR R4 |
|---|---|---|
| PV1-3.1 | code de l'UF d'hébergement | `Location.identifier` (système `…/sid/uf`) |
| PV1-3.9 | libellé de l'UF | `Location.name` |

## Encounter (séjour)

| HL7 v2 | Contenu | FHIR R4 |
|---|---|---|
| MSH-9.2 | événement | `Encounter.status` : A01 donne `in-progress`, A03 donne `finished` |
| MSH-3, MSH-10 | émetteur, identifiant du message | `Encounter.meta.source` = `urn:hl7v2:<émetteur>:<MSH-10>` (lien vers bronze) |
| PV1-2 | classe de patient (I, E) | `Encounter.class` (v3-ActCode `IMP`, `EMER`) |
| PV1-4 | type d'admission (E, R, L, U) | `Encounter.type` (système `v2-0007`) |
| PV1-19.1 | numéro de séjour (NDA) | `Encounter.identifier` (système `…/sid/nda`) |
| PV1-44 | date d'admission | `Encounter.period.start` |
| PV1-45 | date de sortie (A03) | `Encounter.period.end` |
| PV1-36 | mode de sortie (01, 02, 20) | `Encounter.hospitalization.dischargeDisposition` (home, other-hcf, exp) |
| PID-3 / PV1-3 | patient, UF | `Encounter.subject`, `Encounter.location` (références internes au Bundle) |

## Règles

- **Horodatages.** HL7 v2 transmet l'heure locale de l'hôpital, sans fuseau. FHIR exige un fuseau : il est ajouté pour Europe/Paris, avec l'heure d'été et d'hiver.
- **Codes inconnus.** Un code sans correspondance n'est jamais remplacé par une valeur par défaut. La conversion échoue, et le message passe en `erreur` dans bronze, avec son motif.
- **Échappement.** Les séquences d'échappement HL7 (`\T\`, `\F\`, etc.) sont décodées avant l'écriture dans FHIR.
- **Identifiants.** Les systèmes `https://hopital-demo.example/fhir/sid/...` sont fictifs. En production, on utiliserait l'OID de l'établissement et, pour l'identité, l'INS (Identifiant National de Santé), avec son OID.
