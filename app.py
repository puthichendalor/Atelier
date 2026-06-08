from flask import Flask, render_template, request, jsonify
import serial
import serial.tools.list_ports
import time
import threading
from supabase_client import supabase
from datetime import datetime

app = Flask(__name__)
ser = None

last_uid = ""
last_time = 0
COOLDOWN = 2  # seconds

system_mode = "MANUAL"
current_brightness = 0

# -------------------------------

def find_esp():
    keywords = ["CH340", "CP210", "USB Serial", "NodeMCU", "ESP8266"]
    ports = serial.tools.list_ports.comports()
    for p in ports:
        if any(k in p.description for k in keywords):
            print("found esp")
            return p.device
    return None

def connect_esp():
    global ser
    port = find_esp()
    print("FOUND PORT:", port)
    if port:
        try:
            ser = serial.Serial(port, 9600, timeout = 1)
            time.sleep(2)
            return True
        except:
            ser = None
    return False

def read_serial():
    global ser
    print("Reader thread start.")
    while True:
        try:
            if ser and ser.is_open:
                if ser.in_waiting:
                    line = ser.readline().decode(errors="ignore").strip()
                    print("RAW:", repr(line))
                    
                    if line.startswith("UID:"):
                        uid = line.replace("UID:", "").strip()
                        process_card(uid) 
        except Exception as e:
            print("Serial Read Error:", e)
        time.sleep(0.05)

# Get the color of the LED to see if scanning succeed
# 🔵 -> waiting
# 🟢 -> success
# 🔴 -> denied

# Send command to ESP
def send_command(cmd):
    global ser
    
    if ser and ser.is_open:
        print("SENDING:", cmd)
        ser.write((cmd + "\n").encode())
        
        
# Select a member by using UID from the supabase
def get_member_by_uid(uid):
    response = (
        supabase
        .table("members")
        .select("*")
        .eq("uid", uid.strip().upper())
        .execute()
    )
    if len(response.data) > 0:
        return response.data[0]
    return None

def register_exit(member_id):
    create_access_log(
        member_id,
        "GRANTED",
        "EXIT",
        "EXIT"
    )

# Determine what color to display
def process_card(uid):
    global last_uid, last_time, system_mode, current_brightness

    now = time.time()

    if uid == last_uid and now - last_time < COOLDOWN:
        print("IGNORED DUPLICATE SCAN")
        return "IGNORED"

    last_uid = uid
    last_time = now
    
    print("CHECKING UID:", uid)
    uid = uid.strip().upper()
    member = get_member_by_uid(uid)
    print("UID:", uid)
    print("MEMBER:", member)

    # 🔴
    # ---------------------
    
    if not member:
        create_access_log(
            None,
            "DENIED",
            "CARD NOT FOUND",
            "UNKNOWN"
        )
        print("CARD NOT FOUND")
        send_command("RED")
        threading.Thread(target=reset_led, daemon=True).start()
        return "CARD NOT FOUND"
    
    # ---------  exid card ------------
    
    if member["role_type"] == "EXIT_CARD":
        register_exit(member["id"])
        send_command("GREEN")
        
        if system_mode == "AUTO":
            current_brightness= 0
            send_command("ALL_OFF")
        
        threading.Thread(target=reset_led, daemon=True).start()
        return "EXIT REGISTERED"
    
    # ---------------------
    
    if member["membership_status"] != "active":
        create_access_log(
            member["id"],
            "DENIED",
            "MEMBERSHIP EXPIRED",
            "ENTRY"
        )
        print("MEMBERSHIP EXPIRED")
        send_command("RED")
        threading.Thread(target=reset_led, daemon=True).start()
        return "MEMBERSHIP EXPIRED"
    
    # ---------------------
    
    if member["payment_status"] != "paid":
        create_access_log(
            member["id"],
            "DENIED",
            "PAYMENT REQUIRED",
            "ENTRY"
        )
        print("PAYMENT REQUIRED")
        send_command("RED")
        threading.Thread(target=reset_led, daemon=True).start()
        return ("PAYMENT REQUIRED")
    
    # ---------------------

    # 🟢
    create_access_log(
        member["id"],
        "GRANTED",
        "ACCESS GRANTED",
        "ENTRY"
    )
    
    if system_mode == "AUTO":
        current_brightness = 255
        send_command("ALL_ON")
    
    print("ACCESS GRANTED")
    send_command("GREEN")

    threading.Thread(target=reset_led, daemon=True).start()
    return "GRANTED"
    
def create_access_log(member_id, result, reason, event_type):
    supabase.table("access_log").insert({
        "member_id": member_id,
        "scan_time": datetime.now().isoformat(),
        "access_result": result,
        "reason": reason,
        "event_type": event_type
    }).execute()


# If the delay is too long, reset the led to off
# Waiting duration: 2 seconds
def reset_led():
    time.sleep(2)
    send_command("OFF")

# --------------------------------

@app.route('/')
def index():
    return render_template('dashboard.html')

# get uid from ESP8266 then send to the the process card function
# the function will check if it is in database or not
# then it will send command back to ESP8266 to execute result
@app.route('/scan', methods=["POST"])
def scan():
    uid = request.json.get("uid")
    result = process_card(uid)
    return jsonify({"status": result})

@app.route('/api/lighting/mode', methods=["POST"])
def set_mode():
    global system_mode
    mode = request.json.get("mode", "MANUAL").upper()
    if mode in ["AUTO", "MANUAL"]:
        system_mode = mode
        return jsonify({
            "status": "success",
            "current_mode": system_mode
            })
    return jsonify({
        "status": "error",
        "message": "Invalid mode"
    }), 400
    
@app.route('/api/lighting/control', methods=["POST"])
def control_lights():
    global system_mode, current_brightness
    action = request.json.get("action")

    if action == "ON":
        current_brightness = 255
        send_command("ALL_ON")
    elif action == "OFF":
        current_brightness = 0
        send_command("ALL_OFF")
    elif action == "DIM":
        level = request.json.get("level", 128)
        current_brightness = max(0, min(255, int(level)))
        send_command(f"ALL_{current_brightness}")
    
    return jsonify({
        "status": "success",
        "brightness": current_brightness,
        "mode": system_mode
    })
    
@app.route('/api/status', methods=["GET"])
def get_status():
    global system_mode, current_brightness

    try:
        # Fetch entries today
        entries_query = (
            supabase.table("access_log")
            .select("log_id", count="exact")
            .eq("access_result", "GRANTED")
            .eq("event_type", "ENTRY")
            .execute()
        )
        total_entries = entries_query.count if entries_query.count is not None else 0

        # Fetch exits today
        exits_query = (
            supabase.table("access_log")
            .select("log_id", count="exact")
            .eq("access_result", "GRANTED")
            .eq("event_type", "EXIT")
            .execute()
        )
        total_exits = exits_query.count if exits_query.count is not None else 0

        current_occupancy = max(0, total_entries - total_exits)
        
        # Fetch recent access logs (5 rows)
        logs_query = (
            supabase.table("access_log")
            .select("access_result, reason, scan_time, members(first_name, last_name)")
            .order("scan_time", desc=True)
            .limit(5)
            .execute()
        )
        
        raw_logs = logs_query.data if logs_query.data else []
        recent_logs = []
        
        for log in raw_logs:
            member_dict = log.get("members")
            
            if member_dict:
                first = member_dict.get("first_name", "").strip()
                last = member_dict.get("last_name", "").strip()
                full_name = f"{first} {last}".strip() or "Unnamed Member"
            else:
                full_name = "Unknown Card"

            recent_logs.append({
                "member_name": full_name,
                "access_result": log.get("access_result"),
                "deny_reason": log.get("reason"),
                "scan_time": log.get("scan_time")
            })
        
    except Exception as e:
        print("Database error:", e)
        total_entries, total_exits, current_occupancy = 0, 0, 0
        recent_logs = []
    
    return jsonify({
        "mode": system_mode,
        "brightness": current_brightness,
        "occupancy": current_occupancy,
        "entries": total_entries,
        "exits": total_exits,
        "logs": recent_logs
    })


if __name__ == "__main__":
    connect_esp()
    thread = threading.Thread(target=read_serial, daemon=True)
    thread.start()
    app.run(debug=True, use_reloader=False, port=5001)
