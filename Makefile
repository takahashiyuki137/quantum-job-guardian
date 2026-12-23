.DEFAULT_GOAL := local
.PHONY: local test doctor setup demo verify down readonly drill

local:
	python3 -B -m guardian

test:
	python3 -B -m unittest discover -s tests
	python3 -B bench.py

doctor setup demo verify down readonly drill:
	bash runtime/run.sh $@
