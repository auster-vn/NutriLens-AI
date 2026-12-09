FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2 \
    NUTRILENS_LABEL_OCR_LATIN_MODEL=/app/models/latin.onnx \
    PORT=8080

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 tesseract-ocr tesseract-ocr-eng tesseract-ocr-vie \
    && rm -rf /var/lib/apt/lists/*

COPY apps/api/requirements.txt /app/apps/api/requirements.txt
RUN pip install --no-cache-dir -r /app/apps/api/requirements.txt rapidocr-onnxruntime==1.4.4 onnxruntime==1.32.0
COPY apps/api/app/products/label_ocr/install_latin_model.py /tmp/install_latin_model.py
RUN python /tmp/install_latin_model.py /app/models/latin.onnx

COPY apps/api /app/apps/api
COPY tests/evaluation /app/tests/evaluation
COPY data/benchmarks /app/data/benchmarks

RUN useradd --create-home --uid 10001 nutrilens \
    && chown -R nutrilens:nutrilens /app
USER nutrilens

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn app.main:app --app-dir apps/api --host 0.0.0.0 --port ${PORT:-8080}"]
