# from flask import Flask, request, jsonify
# import json
# from datetime import datetime

# app = Flask(__name__)

# @app.route("/camera-event", methods=["POST"])
# def camera_event():

#     try:
#         # Get JSON payload
#         data = request.get_json(force=True)

#         print("\n========== CAMERA EVENT ==========")
#         print(f"Received At: {datetime.now()}")
#         print(json.dumps(data, indent=4))
#         print("==================================\n")

#         # Extract common fields
#         plate_number = data.get("plateNumber")
#         confidence = data.get("confidence")
#         timestamp = data.get("timestamp")

#         print("Plate:", plate_number)
#         print("Confidence:", confidence)
#         print("Time:", timestamp)

#         return jsonify({
#             "success": True,
#             "message": "Event received"
#         }), 200

#     except Exception as e:
#         return jsonify({
#             "success": False,
#             "error": str(e)
#         }), 400


# if __name__ == "__main__":
#     app.run(host="0.0.0.0", port=5000, debug=True)

from flask import Flask, request, jsonify, render_template, send_from_directory
import json
import os
import base64
from datetime import datetime

app = Flask(__name__)

def process_and_save_images(data, timestamp_str):
    """Recursively search for base64 image data and save to events/images/."""
    os.makedirs("events/images", exist_ok=True)
    
    if isinstance(data, dict):
        new_dict = {}
        for k, v in data.items():
            if k in ["PlateImg", "BgImg", "img_data"] and isinstance(v, str) and len(v) > 100:
                try:
                    # Clean potential data URI prefix if present
                    if "," in v:
                        v_clean = v.split(",", 1)[1]
                    else:
                        v_clean = v
                    
                    img_bytes = base64.b64decode(v_clean)
                    img_filename = f"events/images/{k}_{timestamp_str}_{os.urandom(2).hex()}.jpg"
                    with open(img_filename, "wb") as f:
                        f.write(img_bytes)
                    new_dict[k] = img_filename
                    print(f"[{datetime.now()}] Decoded and saved image: {img_filename}")
                except Exception as e:
                    print(f"Error decoding/saving image for key {k}: {e}")
                    new_dict[k] = v
            else:
                new_dict[k] = process_and_save_images(v, timestamp_str)
        return new_dict
    elif isinstance(data, list):
        return [process_and_save_images(item, timestamp_str) for item in data]
    return data

def save_payload_to_file(data, raw_body):
    """Saves the raw request payload to a JSON/text file."""
    os.makedirs("events", exist_ok=True)
    timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Process and save any base64 images if data is JSON
    if data is not None:
        data = process_and_save_images(data, timestamp_str)
    
    # Try to find a plate number to include in the filename for convenience
    plate = ""
    if isinstance(data, dict):
        if "plateNumber" in data:
            plate = f"_{data['plateNumber']}"
        else:
            inner_data = data.get("data", {})
            if isinstance(inner_data, dict):
                plate_info = inner_data.get("ai_snap_picture", {}).get("PlateInfo", [])
                if plate_info and isinstance(plate_info, list) and len(plate_info) > 0:
                    snap_id = plate_info[0].get("SnapId")
                    if snap_id:
                        plate = f"_{snap_id}"
                        
    filename = f"events/event_{timestamp_str}{plate}.json"
    
    try:
        # Save timestamped event file
        with open(filename, "w", encoding="utf-8") as f:
            if data is not None:
                json.dump(data, f, indent=4)
            else:
                f.write(raw_body.decode('utf-8', errors='ignore'))
                
        # Also update the latest_event.json file at the root
        latest_filename = "latest_event.json"
        with open(latest_filename, "w", encoding="utf-8") as f:
            if data is not None:
                json.dump(data, f, indent=4)
            else:
                f.write(raw_body.decode('utf-8', errors='ignore'))
                
        return filename
    except Exception as e:
        print(f"Error saving event to file: {e}")
        return None

@app.route("/camera-event", methods=["GET", "POST"])
def camera_event():
    if request.method == "POST":
        data = None
        try:
            data = request.get_json(silent=True)
        except Exception:
            pass

        # Extract plate number and confidence/score for terminal logging
        plate_number = None
        confidence = None
        if isinstance(data, dict):
            if "plateNumber" in data:
                plate_number = data.get("plateNumber")
                confidence = data.get("confidence")
            else:
                inner_data = data.get("data", {})
                if isinstance(inner_data, dict):
                    plate_info = inner_data.get("ai_snap_picture", {}).get("PlateInfo", [])
                    if plate_info and isinstance(plate_info, list) and len(plate_info) > 0:
                        first_plate = plate_info[0]
                        plate_number = first_plate.get("SnapId")
                        confidence = first_plate.get("confidence") or first_plate.get("score")

        # Save full raw payload to files
        saved_file = save_payload_to_file(data, request.data)
        
        # Print a single clean log line to terminal
        if saved_file:
            plate_log = f"Plate: {plate_number}" if plate_number else "No Plate text in JSON"
            if confidence is not None:
                plate_log += f" (Confidence: {confidence})"
            print(f"[{datetime.now()}] POST /camera-event - {plate_log} - Saved to {saved_file} and latest_event.json")
        else:
            print(f"[{datetime.now()}] POST /camera-event - Received payload (Failed to save to file)")

        if data is None:
            return jsonify({
                "success": False,
                "error": "Invalid JSON or empty body"
            }), 400
            
        return jsonify({
            "success": True,
            "message": "Event received"
        }), 200

    # GET fallback
    print(f"[{datetime.now()}] GET /camera-event")
    return jsonify({
        "success": True,
        "message": "GET OK"
    }), 200
def get_all_events():
    events_dir = "events"
    if not os.path.exists(events_dir):
        return []
    
    # List all event JSON files
    try:
        files = [f for f in os.listdir(events_dir) if f.startswith("event_") and f.endswith(".json")]
    except Exception as ex:
        print(f"Error listing events directory: {ex}")
        return []
        
    # Sort files by name in reverse order to get latest first
    files.sort(reverse=True)
    
    events = []
    # Read the latest 100 events to prevent heavy I/O overhead
    for file in files[:100]:
        filepath = os.path.join(events_dir, file)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Extract info
            plate_number = None
            confidence = None
            camera_name = "ANPR Camera"
            ip = "0.0.0.0"
            channel = "CH1"
            plate_img = ""
            bg_img = ""
            
            # Format time from filename if possible
            base = os.path.basename(file)
            time_str = ""
            if base.startswith("event_") and len(base) >= 21:
                time_part = base[6:21] # 20260623_124129
                try:
                    dt = datetime.strptime(time_part, "%Y%m%d_%H%M%S")
                    time_str = dt.strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    pass
            
            if not time_str:
                mtime = os.path.getmtime(filepath)
                time_str = datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M:%S")
                
            if isinstance(data, dict):
                # Format 1
                if "plateNumber" in data:
                    plate_number = data.get("plateNumber")
                    confidence = data.get("confidence")
                    plate_img = data.get("PlateImg") or data.get("plate_img") or ""
                    bg_img = data.get("BgImg") or data.get("bg_img") or ""
                    camera_name = data.get("camera_name") or data.get("deviceName") or "ANPR Camera"
                    ip = data.get("ip") or "0.0.0.0"
                # Format 2
                else:
                    inner_data = data.get("data", {})
                    if isinstance(inner_data, dict):
                        dev_info_list = inner_data.get("dev_net_info", [])
                        if dev_info_list and len(dev_info_list) > 0:
                            dev_info = dev_info_list[0]
                            camera_name = dev_info.get("device_name") or "ANPR Camera"
                            ip = dev_info.get("ip") or "0.0.0.0"
                            channel = dev_info.get("ChannelName") or "CH1"
                        
                        plate_info_list = inner_data.get("ai_snap_picture", {}).get("PlateInfo", [])
                        if plate_info_list and len(plate_info_list) > 0:
                            first_plate = plate_info_list[0]
                            plate_number = first_plate.get("SnapId")
                            confidence = first_plate.get("confidence") or first_plate.get("score")
                            plate_img = first_plate.get("PlateImg") or ""
                            bg_img = first_plate.get("BgImg") or ""
                            channel = first_plate.get("StrChn") or channel
                        else:
                            # Fallback to alarm_snap_data if present
                            alarm_snap_list = inner_data.get("alarm_snap_data", [])
                            if alarm_snap_list and len(alarm_snap_list) > 0:
                                bg_img = alarm_snap_list[0].get("img_data") or ""
                                channel = alarm_snap_list[0].get("channel") or channel
            
            # Ensure confidence is formatted as integer string / float
            if confidence is not None:
                try:
                    conf_float = float(confidence)
                    if conf_float <= 1.0:
                        confidence = f"{int(conf_float * 100)}"
                    else:
                        confidence = f"{int(conf_float)}"
                except ValueError:
                    confidence = str(confidence)
            else:
                confidence = "0"
                
            events.append({
                "filename": file,
                "timestamp": time_str,
                "plate_number": plate_number or "UNKNOWN",
                "confidence": confidence,
                "camera_name": camera_name,
                "ip": ip,
                "channel": channel,
                "plate_img": plate_img,
                "bg_img": bg_img,
                "raw_payload": data
            })
        except Exception as ex:
            print(f"Error parsing event file {file}: {ex}")
            
    return events

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/events/<path:path>")
def serve_events(path):
    return send_from_directory("events", path)

@app.route("/api/events")
def api_events():
    events = get_all_events()
    return jsonify(events)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)