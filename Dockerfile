FROM python:3.11-slim

# SAFETRIP_DATA_DIR: data is read from /app/data, not from site-packages (the package is pip-installed).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAFETRIP_DATA_DIR=/app/data \
    SAFETRIP_STATIC_DIR=/app/static

WORKDIR /app

# Runtime deps only; pytest/httpx are in requirements-dev.txt (build with --build-arg WITH_DEV=1 to run tests in the image).
COPY requirements.txt requirements-dev.txt pyproject.toml README.md ./
ARG WITH_DEV=0
RUN pip install --no-cache-dir -r requirements.txt \
    && if [ "$WITH_DEV" = "1" ]; then pip install --no-cache-dir -r requirements-dev.txt; fi

COPY safetrip ./safetrip
COPY static ./static
COPY data ./data
COPY scripts ./scripts
COPY tests ./tests

RUN pip install --no-cache-dir --no-deps --no-build-isolation .

EXPOSE 8000

# Default command launches the offline web demo; CLI commands override CMD:
#   docker run --rm --network none --cpus=4 --memory=8g -v "$PWD":/work safetrip safetrip assess --trips /work/trips.jsonl --out /work/assess.jsonl
CMD ["safetrip", "serve", "--host", "0.0.0.0", "--port", "8000"]
