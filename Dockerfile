FROM python:3.12-slim
WORKDIR /app
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt && useradd --uid 10001 --create-home proofgap && mkdir -p /data && chown proofgap:proofgap /data
COPY proofgap ./proofgap
USER 10001
ENV PROOFGAP_DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=2)"
CMD ["uvicorn","proofgap.api:app","--host","0.0.0.0","--port","8000"]
