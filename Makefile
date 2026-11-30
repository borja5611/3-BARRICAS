# Atajos para macOS/Linux. En Windows usa: python tasks.py <comando>
PY ?= python

.PHONY: install seed demo-data run test demo

install:
	$(PY) tasks.py install

seed:
	$(PY) tasks.py seed

demo-data:
	$(PY) tasks.py demo-data

run:
	$(PY) tasks.py run

test:
	$(PY) tasks.py test

demo:
	$(PY) tasks.py demo
