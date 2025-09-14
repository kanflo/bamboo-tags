Start the app with the following command

./run.sh

It uses `pymon` to detect changes to the app and relaunch it.

As we're using Python multiprocessing, we get lots of zombie processes when starting
and these are killed with ./kill.py.


To update the shared data from the REST API, call:

curl -X POST http://127.0.0.1:5000/update/0
