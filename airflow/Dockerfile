# Image Airflow de la plateforme : Airflow 3, plus un environnement Python séparé
# (/opt/outils) pour dbt et le package interop. Les deux ne partagent aucune
# dépendance : une mise à jour de dbt ne peut pas casser Airflow, et inversement.
FROM apache/airflow:3.4.0-python3.12

# /opt appartient à root : le dossier de l'environnement est créé puis confié à l'utilisateur airflow
USER root
RUN mkdir -p /opt/outils && chown airflow: /opt/outils
USER airflow

COPY requirements.txt /tmp/requirements.txt
COPY airflow/requirements-outils.txt /tmp/requirements-outils.txt
RUN python -m venv /opt/outils \
    && /opt/outils/bin/pip install --no-cache-dir -r /tmp/requirements-outils.txt

# Le code (interop, entrepot, référentiels) est monté en lecture seule par Docker Compose
ENV PYTHONPATH=/opt/projet
