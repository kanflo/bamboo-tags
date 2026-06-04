
# WIP!


.PHONY: run code clean

run: .venv/pyvenv.cfg
	. .venv/bin/activate ; clear ; python remotes.py > dimmers.yaml

.venv/pyvenv.cfg: requirements.txt
	rm -rf .venv ; python -m venv .venv ; . .venv/bin/activate ; pip install -r requirements.txt

code: .venv/pyvenv.cfg
	. .venv/bin/activate && code .

clean:
	rm -rf .venv