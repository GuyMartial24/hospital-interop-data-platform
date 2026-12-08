-- Couche bronze : messages HL7 v2 reçus, conservés tels quels et immuables.
-- Rôle : traçabilité (qui a envoyé quoi, quand, avec quel acquittement) et
-- capacité de rejeu. C'est la seule zone qui contient des données identifiantes :
-- en production, accès restreint au rôle technique de l'EAI.

CREATE SCHEMA IF NOT EXISTS bronze;

CREATE TABLE IF NOT EXISTS bronze.hl7_messages (
    id                    bigserial PRIMARY KEY,
    recu_le               timestamptz NOT NULL DEFAULT now(),
    adresse_emetteur      text,
    id_controle           text,          -- MSH-10
    application_emettrice text,          -- MSH-3
    type_message          text,          -- MSH-9.1 (ADT)
    evenement             text,          -- MSH-9.2 (A01, A03)
    message_brut          text NOT NULL,
    empreinte_sha256      char(64) NOT NULL,
    code_ack              char(2) NOT NULL CHECK (code_ack IN ('AA', 'AE', 'AR')),
    detail_ack            text,
    statut_routage        text NOT NULL DEFAULT 'a_router'
                          CHECK (statut_routage IN ('a_router', 'route', 'erreur', 'sans_objet')),
    route_le              timestamptz,
    erreur_routage        text
);

-- Idempotence : un émetteur qui n'a pas reçu l'ACK renvoie le même message
-- (même MSH-10). Seul le premier message accepté est conservé.
CREATE UNIQUE INDEX IF NOT EXISTS ux_hl7_messages_controle_accepte
    ON bronze.hl7_messages (application_emettrice, id_controle)
    WHERE code_ack = 'AA';

CREATE INDEX IF NOT EXISTS ix_hl7_messages_a_router
    ON bronze.hl7_messages (id)
    WHERE statut_routage = 'a_router';

-- Le contenu d'un message reçu ne doit jamais être modifié : seules les
-- colonnes de suivi du routage peuvent évoluer.
CREATE OR REPLACE FUNCTION bronze.interdire_modification_message()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.message_brut IS DISTINCT FROM OLD.message_brut
       OR NEW.recu_le IS DISTINCT FROM OLD.recu_le
       OR NEW.code_ack IS DISTINCT FROM OLD.code_ack THEN
        RAISE EXCEPTION 'bronze.hl7_messages est en ajout seul : message % non modifiable', OLD.id;
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS tr_hl7_messages_immuable ON bronze.hl7_messages;
CREATE TRIGGER tr_hl7_messages_immuable
    BEFORE UPDATE ON bronze.hl7_messages
    FOR EACH ROW EXECUTE FUNCTION bronze.interdire_modification_message();
