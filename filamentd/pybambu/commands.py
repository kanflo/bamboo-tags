"""MQTT Commands"""
CHAMBER_LIGHT_ON = {
    "system": {"sequence_id": "0", "command": "ledctrl", "led_node": "chamber_light", "led_mode": "on",
               "led_on_time": 500, "led_off_time": 500, "loop_times": 0, "interval_time": 0}}
CHAMBER_LIGHT_OFF = {
    "system": {"sequence_id": "0", "command": "ledctrl", "led_node": "chamber_light", "led_mode": "off",
               "led_on_time": 500, "led_off_time": 500, "loop_times": 0, "interval_time": 0}}

SPEED_PROFILE_TEMPLATE = {"print": {"sequence_id": "0", "command": "print_speed", "param": ""}}

GET_VERSION = {"info": {"sequence_id": "0", "command": "get_version"}}

PAUSE = {"print": {"sequence_id": "0", "command": "pause"}}
RESUME = {"print": {"sequence_id": "0", "command": "resume"}}
STOP = {"print": {"sequence_id": "0", "command": "stop"}}

PUSH_ALL = {"pushing": {"sequence_id": "0", "command": "pushall"}}

START_PUSH = { "pushing": {"sequence_id": "0", "command": "start"}}

SEND_GCODE_TEMPLATE = {"print": {"sequence_id": "0", "command": "gcode_line", "param": ""}} # param = GCODE_EACH_LINE_SEPARATED_BY_\n

"""
    j["print"]["command"]       = "ams_filament_setting";
    j["print"]["sequence_id"]   = std::to_string(MachineObject::m_sequence_id++);
    j["print"]["ams_id"]        = ams_id;
    j["print"]["tray_id"]       = tray_id;
    j["print"]["tray_info_idx"] = filament_id;
    j["print"]["setting_id"]    = setting_id;
    // format "FFFFFFFF"   RGBA
    j["print"]["tray_color"]        = tray_color;
    j["print"]["nozzle_temp_min"]   = nozzle_temp_min;
    j["print"]["nozzle_temp_max"]   = nozzle_temp_max;
    j["print"]["tray_type"]         = tray_type;

ABS: {"print":{ "sequence_id":"2010"
                "command":"ams_filament_setting"
                "ams_id":0,
                "tray_id":3,
                "tray_info_idx":"GFB99",
                "tray_color":"161616FF",
                "nozzle_temp_min":240,
                "nozzle_temp_max":270,
                "tray_type":"ABS"}
            "user_id":"1234567890"}
    """
SEND_AMS_FILAMENT = {"print":{
                        "sequence_id":"0",
                        "command":"ams_filament_setting",
                        "ams_id":0,
                        "tray_id":0,
                        "tray_info_idx":"GFL99",
                        "tray_color":"FF0000FF",
                        "nozzle_temp_min":190,
                        "nozzle_temp_max":250,
                        "tray_type":"PLA",
                        "setting_id":"",
                        #"tray_sub_brands":"eSun",  # NSTD
                        #"tray_weight":"500",  # NSTD
                        #"tray_diameter":"1.75",  # NSTD
#                        "tray_temp":"55",  # NSTD
#                        "bed_temp":"50",  # NSTD
#                        "tray_uuid":"00000000000000000000000000000001",  # NSTD
                        }
                    }

# X1 only currently
GET_ACCESSORIES = {"system": {"sequence_id": "0", "command": "get_accessories", "accessory_type": "none"}}
