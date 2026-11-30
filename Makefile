.PHONY: data test eval serve package docker-build docker-eval

PYTHON ?= python

data:
	$(PYTHON) scripts/generate_data.py

test:
	pytest -v

eval:
	$(PYTHON) scripts/eval.py

package:
	$(PYTHON) scripts/build_package.py

serve:
	safetrip serve --host 127.0.0.1 --port 8000

docker-build:
	docker build -t safetrip-mangystau:latest .

docker-eval:
	docker run --rm --network none --cpus=4 --memory=8g safetrip-mangystau:latest python scripts/eval.py
