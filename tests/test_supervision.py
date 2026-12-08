"""Tests des seuils de la supervision des flux HL7."""

from interop.supervision import Bilan, anomalies

SAIN = Bilan(recus=1000, acceptes=995, rejetes=5, erreurs_routage=0, en_attente=3, attente_max_min=0.5)


def test_flux_sains_sans_anomalie():
    """Quelques messages en cours de routage et 0,5 % de rejets : rien à signaler."""
    assert anomalies(SAIN) == []


def test_retard_de_routage_detecte():
    """Un message en attente depuis plus de 15 minutes signale un routeur ou un serveur FHIR arrêté."""
    bilan = Bilan(**{**SAIN.__dict__, "en_attente": 40, "attente_max_min": 22.0})
    [probleme] = anomalies(bilan)
    assert "40 message(s) en attente" in probleme and "22 min" in probleme


def test_erreurs_de_routage_detectees():
    """Un seul message en erreur de routage suffit à alerter."""
    bilan = Bilan(**{**SAIN.__dict__, "erreurs_routage": 1})
    assert any("erreur de routage" in p for p in anomalies(bilan))


def test_taux_de_rejet_excessif_detecte():
    """Au-delà de 5 % de messages rejetés, l'émetteur doit être contacté."""
    bilan = Bilan(**{**SAIN.__dict__, "acceptes": 900, "rejetes": 100})
    assert any("taux de rejet 10.0%" in p for p in anomalies(bilan))


def test_aucun_message_recu_pas_de_division_par_zero():
    """Une fenêtre sans message ne provoque ni erreur ni fausse alerte."""
    vide = Bilan(recus=0, acceptes=0, rejetes=0, erreurs_routage=0, en_attente=0, attente_max_min=None)
    assert vide.taux_rejet == 0.0 and anomalies(vide) == []
