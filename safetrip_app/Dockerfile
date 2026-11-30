FROM python:3.12-slim
WORKDIR /app
# The CLI uses only the standard library; the web demo additionally needs fastapi + uvicorn.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Optional online Neon sync (psycopg2): docker build --build-arg WITH_NEON=1 ...
ARG WITH_NEON=0
COPY requirements-neon.txt .
RUN if [ "$WITH_NEON" = "1" ]; then pip install --no-cache-dir -r requirements-neon.txt; fi
COPY . .
# Gemma-3-270M weights (~308 MB) are OPTIONAL. By default nothing is downloaded, so the image builds
# without internet and the app runs in "knowledge base" mode. Two ways to get the on-device SLM:
#   1) online build:   docker build --build-arg WITH_SLM=1 -t safetrip .
#   2) offline build:  put the files into data/models/gemma-3-270m-q4/ BEFORE building (see README),
#      or mount them at run time: -v "$PWD/data/models:/app/data/models:ro"
ARG WITH_SLM=0
RUN if [ "$WITH_SLM" = "1" ] && [ ! -f data/models/gemma-3-270m-q4/model_q4.onnx_data ]; then \
      python tools/download_slm.py; \
    fi
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 SAFETRIP_DATA_DIR=/app/data
# Fully offline:  docker run --rm --network none -v "$PWD/out:/app/out" safetrip assess --trips data/trips_val.jsonl --graph data/geo/test_graph.geojson --out out/assess_val.jsonl
ENTRYPOINT ["python", "-m", "safetrip"]
