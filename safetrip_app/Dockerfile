FROM python:3.12-slim
WORKDIR /app
# The CLI uses only the standard library; the web demo additionally needs fastapi + uvicorn.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN if [ ! -f data/models/gemma-3-270m-q4/model_q4.onnx_data ]; then python tools/download_slm.py; fi
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
# Fully offline:  docker run --rm --network none -v "$PWD/out:/app/out" safetrip assess --trips data/trips_val_synth.jsonl --graph data/geo/test_graph.geojson --out out/assess_val.jsonl
ENTRYPOINT ["python", "-m", "safetrip"]
