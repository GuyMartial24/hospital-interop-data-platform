# Image commune aux services Python de la chaîne (récepteur MLLP, émetteur ADT, routeur FHIR)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DONNEES=/app/data

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY interop/ interop/
COPY data/ data/

# Les services ne tournent pas en root
RUN useradd --system --uid 10001 interop
USER interop
