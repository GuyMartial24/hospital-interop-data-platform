# Raccourcis de la démonstration (Linux, macOS, WSL).
# Sous Windows sans make, chaque cible indique la commande équivalente.

COMPOSE = docker compose
EMETTEUR = $(COMPOSE) run --rm -T emetteur

.PHONY: init demo historique admission erreurs logs rejeu-fhir test qualite arret purge

init:            ## Crée .env avec des secrets aléatoires (python scripts/initialiser_env.py)
	python scripts/initialiser_env.py

demo: init       ## Démarre toute la pile puis rejoue l'historique des séjours
	$(COMPOSE) up -d --build --wait
	$(EMETTEUR) historique

historique:      ## Rejoue l'historique (idempotent : un second rejeu ne crée aucun doublon)
	$(EMETTEUR) historique

admission:       ## Envoie 3 admissions en direct et affiche messages et ACK
	$(EMETTEUR) admission --nombre 3

erreurs:         ## Montre les acquittements AE et AR sur des messages défectueux
	$(EMETTEUR) erreurs

logs:            ## Suit les acquittements du récepteur MLLP en direct
	$(COMPOSE) logs -f mllp-listener

rejeu-fhir:      ## Reconstruit le serveur FHIR à partir de bronze (après changement de règles ou de clé)
	$(COMPOSE) stop routeur hapi
	$(COMPOSE) exec -T postgres sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < infra/postgres/maintenance/reinitialiser_fhir.sql
	$(COMPOSE) up -d hapi routeur

test:            ## Tests unitaires et d'intégration
	python -m pytest -q

qualite:         ## PEP 8 et PEP 257 (ruff) et docstring sur chaque fonction
	ruff check . && ruff format --check . && python scripts/verifier_docstrings.py

arret:           ## Arrête la pile en conservant les données
	$(COMPOSE) down

purge:           ## Arrête la pile et supprime les données (volumes)
	$(COMPOSE) down -v
