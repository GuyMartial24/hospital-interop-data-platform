# Image de l'assistant de questions en langage naturel (Streamlit), séparée des services HL7
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    PYTHONPATH=/app

WORKDIR /app
COPY assistant/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY assistant/ assistant/

RUN useradd --system --uid 10002 assistant
USER assistant

EXPOSE 8501
CMD ["streamlit", "run", "assistant/app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--client.toolbarMode=minimal"]
