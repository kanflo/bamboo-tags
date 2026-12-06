# Backend tests

Tests of the backend services and the web app's helpers. They run on their
own: no backend, shelf or printer is needed, and they never contact a real
shelf.

## Running them

From the repo root:

```bash
make test
```

The first run makes a venv of its own, `shelfbackend/venvtest`, with the
backend's packages and pytest, so the service venvs don't get pytest. It is
made again when `requirements.txt` or `requirements-test.txt` changes. It needs
Python 3.10 or later. If your `python3` is older, name another:

```bash
make test PYTHON=python3.12
```

Extra pytest options go in `TEST_ARGS`:

```bash
make test TEST_ARGS="-v -k corrupt"
```

## Running them by hand

Run pytest from `shelfbackend/`, since the tests import the backend modules
from there:

```bash
cd shelfbackend
venvtest/bin/pytest tests
```

- One file: `venvtest/bin/pytest tests/test_saving.py`
- One test: `venvtest/bin/pytest tests/test_saving.py::TestCorruptSettings::test_not_text`
- Tests whose names match: `venvtest/bin/pytest tests -k corrupt`
- Each test's name and result, with log output: `venvtest/bin/pytest tests -v -s`

The tests use Python's built-in `unittest`, so any backend venv runs them
without pytest too:

```bash
cd shelfbackend
venv/bin/python -m unittest discover -s tests -t .
```

## What they cover

| File | Covers |
| --- | --- |
| `test_backend_debug.py` | Verbose logging of the backend and the shelf, kept over restarts |
| `test_backend_tags.py` | Tags found in the shelf, incl. a written tag reported by both the shelf and the web app |
| `test_backend_leds.py` | Slot LEDs set by the backend, incl. turning a slot off when its tag is removed |
| `test_framing.py` | The framing of messages between the backend and its clients |
| `test_health.py` | The shelf's health report through the REST API, the backend's warnings and the web app's view of it |
| `test_readers.py` | Tag reader states from the shelf through the REST API and the backend to the web app |
| `test_messages.py` | Messages as written to the log, with secrets hidden |
| `test_ota_cancel.py` | Cancelling a shelf upgrade: the CANCEL answer to its progress report, and progress that never goes back |
| `test_printersync.py` | Sending tags to the printer until the AMS matches, and the LEDs that show it |
| `test_rest_filter.py` | The REST API's filter of other shelves and its access log filter |
| `test_shelflog.py` | The shelf log app, incl. leaving out the rc522 debug lines unless asked for |
| `test_saving.py` | Saving the settings and the last tag safely, and corrupt files |

`helpers.py` makes a `FilamentBackend` without its sockets and threads, with a
fake shelf, for the tests that handle messages.

## Writing a test

Add a `test_*.py` file with `unittest.TestCase` classes. Tests that save files
point `cfg.data_dir` at a temporary folder, see `DataDirTest` in
`test_saving.py`, so they never touch `shelfbackend/data`.
