.PHONY: test sample clean

PYTHON ?= python3

test:
	$(PYTHON) -m py_compile scripts/*.py
	$(PYTHON) -m unittest discover -s tests -v

sample:
	$(PYTHON) scripts/build_apkg.py --cards examples/cards.sample.json --out example.apkg --deck-name "Example Deck"
	$(PYTHON) scripts/validate_apkg.py example.apkg

clean:
	rm -rf __pycache__ scripts/__pycache__ tests/__pycache__ .pytest_cache
	rm -f example.apkg
