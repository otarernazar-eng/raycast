FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.txt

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
