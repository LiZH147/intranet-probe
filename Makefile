.PHONY: demo test check-fleet compile

demo:
	python3 probe.py demo --port 8787

test:
	python3 -m unittest discover -s tests -t .

check-fleet:
	python3 probe.py check-fleet --config config/fleet.example.json

compile:
	python3 -m py_compile probe.py probe_app/*.py scripts/*.py
	node --check probe_app/web/app.js
