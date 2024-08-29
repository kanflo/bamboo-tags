#!/usr/bin/env python
#
# Copyright (c) 2024 Johan Kanflo (github.com/kanflo)
#
# Permission is hereby granted, free of charge, to any person obtaining
# a copy of this software and associated documentation files (the
# "Software"), to deal in the Software without restriction, including
# without limitation the rights to use, copy, modify, merge, publish,
# distribute, sublicense, and/or sell copies of the Software, and to
# permit persons to whom the Software is furnished to do so, subject to
# the following conditions:
#
# The above copyright notice and this permission notice shall be
# included in all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
# EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
# MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
# NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
# LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
# OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
# WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

#
# A microservice for serving filament information
#

import sys
_missing_imports = []
try:
    from flask import Flask, request, abort
except ImportError:
    _missing_imports.append("flask")
try:
    import requests
except ImportError:
    _missing_imports.append("requests")
try:
    from peewee import *
    from playhouse.shortcuts import *
except ImportError:
    _missing_imports.append("peewee")
if len(_missing_imports) > 0:
    print("Missing requirements")
    print("sudo -H python3 -m pip install %s" % (" ".join(_missing_imports)))
    sys.exit(1)
import sys
import datetime
import logging
import datetime
import json
from filamentchange import FilamentChanger
from urllib.parse import unquote
from threading import Thread

app = Flask(__name__)

if len(sys.argv) < 2:
    print("Usage: %s <database> [port]" % sys.argv[0])
    sys.exit(1)

db = SqliteDatabase(sys.argv[1])

if len(sys.argv) == 3:
    port = int(sys.argv[2])
else:
    port = 31313

class BaseModel(Model):
    class Meta:
        database = db # This model uses the "filament.db" database.

class Filament(BaseModel):
    tag_id = CharField(unique = True)
    added_on = DateTimeField(default = datetime.datetime.utcnow())
    updated_on = DateTimeField()
    owner = CharField()
    id = CharField()
    maker = CharField(null = True)
    type = CharField()
    color_name = CharField(null = True)
    color_rgb = CharField()
    temperature = IntegerField(null = True)
    bed_temperature = IntegerField(null = True)


db.connect()
db.create_tables([Filament])

# TODO: Filement/slot

def get_filament_by_tag(tag_id: str) -> dict:
    tag_id = tag_id.lower()
    try:
        obj = Filament.get(tag_id = tag_id)
    except Filament.DoesNotExist:
        return None
    o = model_to_dict(obj)
    # model_to_dict does not format dates
    try:
        o['added_on'] = str(obj.added_on.strftime('%Y-%m-%d %H:%M:%S'))
    except AttributeError:
        # String is not a date string
        o['added_on'] = None
    try:
        o['updated_on'] = str(obj.updated_on.strftime('%Y-%m-%d %H:%M:%S'))
    except AttributeError:
        o['updated_on'] = None
    return o

def update_filament(tag_id: str, post_dict: dict) -> bool:
    tag_id = tag_id.lower()
    o = {}
    # Convert to ImmutableMultiDict to dict
    for k in post_dict:
        o[k] = post_dict[k]
    o["tag_id"] = tag_id
    try:
        obj = Filament.get(tag_id = tag_id)
        try:
            update_model_from_dict(obj, o)
        except AttributeError as e:
            logging.error(e)
    except Filament.DoesNotExist:
        o['tag_id'] = tag_id
        obj = Filament(**o)

    obj.updated_on = datetime.datetime.utcnow()
    try:
        obj.save()
        return True
    except KeyError as e:
        logging.error("Exception occurred", exc_info=True)
        return False
    except IntegrityError as e:
        logging.error("IntegrityError:")
        logging.error(o)
        logging.error(e)
        logging.error(obj)
        return False
    except OperationalError as e:
        logging.error("peewee operational error:")
        logging.error(e)
        return False

def delete_filament(tag_id: str) -> bool:
    tag_id = tag_id.lower()
    try:
        obj = Filament.get(tag_id = tag_id)
        obj.delete_instance()
        return True
    except IndexError:
        return False

@app.route("/")
def index():
    return "Index!"


@app.route("/filament")
def all_info():
    abort(404)


@app.route("/filament/<string:tag_id>", methods = ['POST', 'GET', 'DELETE'])
def filament_by_tag(tag_id: str) -> str:
    if request.method == 'POST':
        logging.debug(request)
        logging.debug(request.form)
        if update_filament(tag_id, request.form):
            return "OK"
        else:
            abort(400)
    elif request.method == 'GET':
        filament: Filament|None = get_filament_by_tag(tag_id)
        if filament is None:
            abort(404)
        return f"{filament}"
    elif request.method == 'DELETE':
        if delete_filament(tag_id):
            return "OK"
        else:
            abort(404)


def filament_update_thread(client_ip: str, ams_index: int, tag_data: list[str]) -> None:
    """Thread to update filament

    Args:
        client_ip (str): IP of shelf
        ams_index (int): AMS index to change (1..4)
        tag_data (list[str]): Tag data
    """
    requests.get(f"http://{client_ip}:31313/led/green/{ams_index}/blinkslow")
    device_type = "P1S"
    serial = "<printer serial>"
    host = "<printer IP address>"
    access_code = "<printer access code>"
    try:
        c = FilamentChanger(device_type, serial, host, access_code)
        # TODO: Loookup PLA below. What are the other valid settings?
        logger.info(f">>>>>> {tag_data}")
        bambu_type: str = tag_data[5]
        color: str = tag_data[7].upper()
        nozzle_temp_low: int = int(tag_data[8])
        nozzle_temp_high: int = nozzle_temp_low + 20
        logger.info(f"Setting type:{bambu_type} color:{color} low:{nozzle_temp_low} high:{nozzle_temp_high}")
        success = c.change_filament(ams_index - 1, bambu_type, "PLA", color, nozzle_temp_low, nozzle_temp_high)
        if success:
            logger.info("Success")
            requests.get(f"http://{client_ip}:31313/led/green/{ams_index}/on")
        else:
            logger.error("Failed")
            requests.get(f"http://{client_ip}:31313/led/green/{ams_index}/off")
            requests.get(f"http://{client_ip}:31313/led/red/{ams_index}/blinkfast")
    except Exception as e:
        logger.error("Failed setting AMS", exc_info=True)
        requests.get(f"http://{client_ip}:31313/led/red/{ams_index}/blinkfast")

@app.route("/ams/slot/<int:ams_index>", methods = ['GET'])
#@app.route("/ams/slot/<int:ams_index>/?tag_id=0x...'&tag_data=...", methods = ['GET'])
def filament_ams_set(ams_index: int) -> str:
    tag_id = request.args.get("tag_id")
    tag_data = request.args.get("tag_data")
    if tag_id is None or tag_data is None:
        abort(400)
    else:
        logger.info(tag_data)
        tag_data = unquote(tag_data)
        logger.info(tag_data)
        tag_data = tag_data.split("@")
        logger.info(tag_data)
        logger.info(f"AMS slot: {ams_index}, tag id:{tag_id}, data:{tag_data}")
        t = threading.Thread(target=filament_update_thread, args=(request.remote_addr, ams_index, tag_data,))
        t.start()
        return "OK"

# https://stackoverflow.com/questions/56554159/typeerror-object-of-type-datetime-is-not-json-serializable-with-serialize-fu
class DateTimeEncoder(json.JSONEncoder):
    def default(self, z):
        if isinstance(z, datetime.datetime):
            return (str(z))
        else:
            return super().default(z)


if __name__ == "__main__":
#    level = logging.INFO # causes every HTTP op to be logged...
    level = logging.INFO
    logger = logging.getLogger()
    handler = logging.StreamHandler()
    log_formatter = logging.Formatter('%(asctime)s %(levelname)s %(funcName)s(%(lineno)d) %(message)s')
    handler.setFormatter(log_formatter)
    logger.addHandler(handler)
    logger.setLevel(level)
    app.run(host = '0.0.0.0', port = port)
