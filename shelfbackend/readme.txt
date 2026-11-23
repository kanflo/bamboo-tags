The system is now updated in several pieces

app_backend.py : keeps track of all the data (hence "backend")
app_printer.py : syncs data from the printer to the backend
app_rest.py : handles the REST api called by the filament shelf and the web app
app_web.py : the web app (NiceGUI)


Running:

. venv/bin/activate.fish
clear ; pymon app_backend.py

. venv/bin/activate.fish
clear ; python app_printer.py

. venv/bin/activate.fish
clear ; python client.py



Old stuff below:

Start the app with the following command

./run.sh

It uses `pymon` to detect changes to the app and relaunch it.

As we're using Python multiprocessing, we get lots of zombie processes when starting
and these are killed with ./kill.py.


To update the shared data from the REST API, call:

curl -X POST http://127.0.0.1:5000/update/0
