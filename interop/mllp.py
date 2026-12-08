"""Encadrement MLLP (Minimal Lower Layer Protocol) des messages HL7 v2.

Sur TCP, chaque message HL7 est entouré de trois octets de contrôle :
    <VT> message <FS><CR>     soit  0x0B ... 0x1C 0x0D
C'est ce qui permet au récepteur de savoir où un message commence et finit
dans un flux continu, plusieurs messages pouvant transiter sur la même connexion.
"""

from __future__ import annotations

import asyncio

DEBUT = b"\x0b"  # VT, Vertical Tab
FIN = b"\x1c\x0d"  # FS + CR
ENCODAGE = "utf-8"
TAILLE_MAX = 1_000_000  # garde-fou : un message ADT fait quelques Ko


class ErreurMLLP(Exception):
    """Trame MLLP invalide (octet de début absent, message trop long...)."""


def encadrer(message: str) -> bytes:
    """Ajoute l'enveloppe MLLP autour d'un message HL7 (segments séparés par CR)."""
    return DEBUT + message.encode(ENCODAGE) + FIN


def desencadrer(trame: bytes) -> str:
    """Retire l'enveloppe MLLP d'une trame complète."""
    if not trame.startswith(DEBUT) or not trame.endswith(FIN):
        raise ErreurMLLP("trame MLLP mal formée")
    return trame[len(DEBUT) : -len(FIN)].decode(ENCODAGE)


async def lire_message(lecteur: asyncio.StreamReader) -> str | None:
    """Lit le prochain message MLLP du flux ; None si la connexion est fermée.

    Les octets parasites avant <VT> (keep-alive, bruit) sont ignorés, comme le
    font la plupart des moteurs d'interface.
    """
    try:
        await lecteur.readuntil(DEBUT)
        contenu = await lecteur.readuntil(FIN)
    except asyncio.IncompleteReadError:
        return None
    except asyncio.LimitOverrunError as exc:
        raise ErreurMLLP("message trop long") from exc
    if len(contenu) > TAILLE_MAX:
        raise ErreurMLLP("message trop long")
    return contenu[: -len(FIN)].decode(ENCODAGE)
