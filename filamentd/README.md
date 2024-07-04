# Filament Database

This little piggy is a mediator between the `picow-tags` application and your Bambu printer.
It defines a REST API to a simple sqlite database holding your filement data and also a small server
that attempts to synchronize your filament shelf with your Bambu printer. The code for talking to the printer
is borrowed from [Greg Hesp's excellent ha-bambulab](https://github.com/greghesp/ha-bambulab) Home Assistant add-on. The printer talk stuff is not available as a separate git or package yet which is why I have made a copy here. All the stuff in `pybambu/` bears Greg's copyright.

Settings things up, first create yor Python venv:

```
% python -m venv venv && . venv/bin/activate && pip install -r requirements.txt
```

then start the server with:

```
% ./filamentd.py filament.sqlite
```

If the database cannot be found, it will be created and initialized.
