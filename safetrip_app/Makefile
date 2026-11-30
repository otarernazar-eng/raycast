.PHONY: data test eval run tiles docker docker-slm docker-run

PY ?= python

data:
	$(PY) tools/build_data.py

test:
	$(PY) -m unittest discover -s tests -v

eval:
	$(PY) tools/evaluate.py

run:
	$(PY) main.py

tiles:
	$(PY) tools/cache_tiles.py 6 11

docker:
	docker build -t safetrip .

docker-slm:
	docker build --build-arg WITH_SLM=1 -t safetrip .

docker-run:
	docker run --rm --network none -v "$(CURDIR)/out:/app/out" safetrip assess --trips data/trips_val.jsonl --graph data/geo/test_graph.geojson --out out/assess_val.jsonl
	docker run --rm --network none -v "$(CURDIR)/out:/app/out" safetrip ask --questions data/qa_val.jsonl --out out/answers_val.jsonl
