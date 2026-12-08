FROM python:3.12-slim

# Tesseract for OCR of scanned statements (used through PyMuPDF).
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    TESSDATA_PREFIX=/usr/share/tesseract-ocr/5/tessdata

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY smsf_auditor ./smsf_auditor
COPY knowledge ./knowledge
COPY ui ./ui
COPY .streamlit ./.streamlit

RUN useradd --create-home appuser && mkdir -p /app/data && chown -R appuser /app/data
USER appuser

EXPOSE 8000 8501
CMD ["uvicorn", "smsf_auditor.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
