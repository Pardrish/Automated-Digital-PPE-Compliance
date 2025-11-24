import cv2
import sqlite3
import time
import os
import numpy as np
from datetime import datetime
from ultralytics import YOLO
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

# --- CONFIGURATION ---
DB_PATH = "alerts.db"
SNAPSHOT_DIR = "snapshots"
MODEL_PATH = r"C:\Users\dirip\OneDrive\Desktop\project\Aegis(A protective shield)\finalBest.pt"
os.makedirs(SNAPSHOT_DIR, exist_ok=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Load Models
try:
    ppe_model = YOLO(MODEL_PATH)
    print("✅ YOLO Model Loaded")
except:
    print("❌ YOLO Model failed")
    exit()

face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

# Setup Database Connection (Shared with app.py)
def get_db():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def get_ppe_settings():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT helmet, vest, gloves, mask, glasses FROM ppe_config ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    conn.close()
    if row:
        return {'helmet': bool(row[0]), 'vest': bool(row[1])}
    return {'helmet': False, 'vest': False}

last_alert_time = 0

def save_alert(alert_type, text, frame):
    global last_alert_time
    if time.time() - last_alert_time < 3: return # Prevent spam

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    filename = f"{alert_type}_{int(time.time())}.jpg"
    filepath = os.path.join(SNAPSHOT_DIR, filename)
    cv2.imwrite(filepath, frame)

    conn = get_db()
    c = conn.cursor()
    if alert_type == "unauthorized":
        c.execute("INSERT INTO unauthorized_alerts (timestamp, snapshot_path) VALUES (?,?)", (timestamp, filename))
    else:
        c.execute("INSERT INTO ppe_alerts (employee_id, violation, timestamp, snapshot_path) VALUES (?,?,?,?)",
                  (alert_type, text, timestamp, filename))
    conn.commit()
    conn.close()
    last_alert_time = time.time()
    print(f"🚨 ALERT: {text}")

def generate_frames():
    # Force Laptop Camera (0)
    camera = cv2.VideoCapture(0)
    
    while True:
        success, frame = camera.read()
        if not success: break
        
        # 1. Processing
        ppe_rules = get_ppe_settings()
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.1, 4)
        
        is_person = len(faces) > 0
        
        # Draw Faces
        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x+w, y+h), (255, 0, 0), 2)
            
        # YOLO Detection
        detected_classes = []
        results = ppe_model(frame, verbose=False)
        for result in results:
            for box in result.boxes:
                cls_id = int(box.cls[0])
                cls_name = ppe_model.names[cls_id].lower()
                detected_classes.append(cls_name)
                # Draw Box
                b = box.xyxy[0].cpu().numpy().astype(int)
                cv2.rectangle(frame, (b[0], b[1]), (b[2], b[3]), (0, 255, 0), 2)
                cv2.putText(frame, cls_name, (b[0], b[1]-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)

        # Alerts
        violation_list = []
        if 'person' in detected_classes or is_person:
            if ppe_rules.get('helmet') and 'helmet' not in detected_classes and 'hardhat' not in detected_classes:
                violation_list.append("No Helmet")
            if ppe_rules.get('vest') and 'vest' not in detected_classes:
                violation_list.append("No Vest")
            
            if violation_list and is_person:
                cv2.putText(frame, "VIOLATION!", (50, 50), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 255), 3)
                save_alert("Employee_1", ", ".join(violation_list), frame)

        # 2. Encode for Streaming
        ret, buffer = cv2.imencode('.jpg', frame)
        frame_bytes = buffer.tobytes()
        yield (b'--frame\r\n'
               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')

@app.get("/video_feed")
def video_feed():
    return StreamingResponse(generate_frames(), media_type="multipart/x-mixed-replace; boundary=frame")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8001)