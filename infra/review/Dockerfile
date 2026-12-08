FROM node:22-bookworm-slim AS web
WORKDIR /build
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/package.json
RUN npm ci
COPY apps/web apps/web
ENV NEXT_PUBLIC_API_BASE_URL="" NEXT_TELEMETRY_DISABLED=1 NUTRILENS_STANDALONE=1 NUTRILENS_REVIEW_INSTANCE=1
RUN npm run build:web

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production NUTRILENS_REVIEW_INSTANCE=1 \
    OMP_THREAD_LIMIT=1 OPENBLAS_NUM_THREADS=1 MALLOC_ARENA_MAX=2 \
    NUTRILENS_LABEL_OCR_LATIN_MODEL=/app/models/latin.onnx \
    NUTRILENS_DATABASE_URL=sqlite+aiosqlite:////tmp/nutrilens-review.db \
    NUTRILENS_ENVIRONMENT=production NUTRILENS_AUTH_COOKIE_SECURE=true
RUN apt-get update && apt-get install -y --no-install-recommends nginx-light openssl \
    libglib2.0-0 libgl1 libstdc++6 tesseract-ocr-eng tesseract-ocr-vie && rm -rf /var/lib/apt/lists/*
COPY apps/api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt rapidocr-onnxruntime==1.4.4 onnxruntime==1.32.0
COPY apps/api apps/api
RUN python apps/api/app/products/label_ocr/install_latin_model.py /app/models/latin.onnx
COPY tests/evaluation tests/evaluation
COPY data/benchmarks data/benchmarks
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /build/apps/web/.next/standalone /app/ui/
COPY --from=web /build/apps/web/.next/static /app/ui/apps/web/.next/static
COPY --from=web /build/apps/web/public /app/ui/apps/web/public
COPY infra/review /app/infra/review
RUN useradd --create-home --uid 10001 nutrilens && chown -R nutrilens:nutrilens /app/ui
USER nutrilens
EXPOSE 8080
CMD ["python", "infra/review/serve.py"]
