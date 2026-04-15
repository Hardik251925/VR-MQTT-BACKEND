# ============================================================
# Python Backend — FastAPI + AWS IoT Core MQTT + Redis
# File: main.py
# Description: Complete backend for VR Environment Generator
# ============================================================

import json
import time
import uuid
import asyncio
from typing import Optional
from contextlib import asynccontextmanager

import redis
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from mqtt_client import MQTTClient
from environment_generator import EnvironmentGenerator

# ============================================================
# App Initialization
# ============================================================

# Lifespan defined after all functions, so use late-binding approach
app = FastAPI(title="VR Environment Generator API", version="1.0.0")

# CORS middleware — sabhi origins allow (production mein restrict karna)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Redis client — session state store karne ke liye
redis_client = redis.Redis(host="localhost", port=6379, db=0, decode_responses=True)

# MQTT client — AWS IoT Core se connect hoga
mqtt = MQTTClient()

# Active generation tasks track karne ke liye
active_tasks = {}

# ============================================================
# Pydantic Models — Request/Response schemas
# ============================================================

class GenerateRequest(BaseModel):
    """Environment generate karne ka request"""
    prompt: str = Field(..., min_length=1, max_length=5000)  # Max 5000 chars — DoS prevention
    session_duration_minutes: int = Field(default=30, ge=5, le=120)  # Min 5, Max 120 minutes

class ConnectVRRequest(BaseModel):
    """VR connection ke liye mobile device info"""
    session_id: str = Field(..., min_length=1, max_length=50)
    bluetooth_address: str = Field(..., min_length=1, max_length=100)
    ip_address: str = Field(..., min_length=1, max_length=50)

class StopRequest(BaseModel):
    """Koi bhi process stop karne ka request"""
    session_id: str = Field(..., min_length=1, max_length=50)
    reason: str = Field(default="user_cancelled", max_length=200)

class SessionState:
    """
    Session ke possible states
    Note: Simple class use ho rahi hai (not Enum) taaki Redis JSON 
    serialization mein koi issue na ho
    """
    GENERATING = "generating"
    GENERATED = "generated"
    CANCELLED = "cancelled"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    SESSION_ACTIVE = "session_active"
    SESSION_PAUSED = "session_paused"
    SESSION_COMPLETED = "session_completed"
    SESSION_STOPPED = "session_stopped"

# ============================================================
# Helper Functions
# ============================================================

def get_session_safe(session_id: str) -> Optional[dict]:
    """Redis se session data fetch karo — background tasks ke liye (no HTTPException)"""
    data = redis_client.get(f"session:{session_id}")
    if not data:
        return None
    return json.loads(data)

def get_session(session_id: str) -> dict:
    """Redis se session data fetch karo — API endpoints ke liye"""
    data = redis_client.get(f"session:{session_id}")
    if not data:
        raise HTTPException(status_code=404, detail="Session not found")
    return json.loads(data)

def save_session(session_id: str, data: dict):
    """
    Redis mein session data save karo
    
    NOTE: Production mein Redis WATCH/MULTI/EXEC ya Lua script use karo
    race condition se bachne ke liye (timer loop + heartbeat monitor 
    dono simultaneously write kar sakte hain)
    """
    redis_client.set(f"session:{session_id}", json.dumps(data))
    # 2 hour expiry — cleanup ke liye
    redis_client.expire(f"session:{session_id}", 7200)

def publish_event(topic: str, payload: dict):
    """MQTT pe event publish karo"""
    payload["timestamp"] = int(time.time())
    mqtt.publish(topic, json.dumps(payload))

# ============================================================
# SCREEN 1: Environment Generation APIs
# ============================================================

@app.post("/api/generate-environment")
async def generate_environment(req: GenerateRequest, background_tasks: BackgroundTasks):
    """
    Step 1: User prompt bhejega → Environment generation start hogi
    - Session create hoga
    - Background mein generation chalegi
    - MQTT se har second progress jayegi
    """
    # Unique session ID generate karo
    session_id = str(uuid.uuid4())[:8]
    
    # Session data Redis mein save karo
    session_data = {
        "session_id": session_id,
        "prompt": req.prompt,
        "session_duration_minutes": req.session_duration_minutes,
        "session_duration_seconds": req.session_duration_minutes * 60,
        "state": SessionState.GENERATING,
        "progress": 0,
        "current_stage": 1,
        "created_at": int(time.time()),
        "environment_json": None,
        "bluetooth_address": None,
        "ip_address": None,
        "timer_elapsed": 0,
        "total_pause_duration": 0,  # Total seconds paused — timer accuracy ke liye
        "is_paused": False,
        "mobile_connected": True,
        "vr_connected": False,
    }
    save_session(session_id, session_data)
    
    # Background task mein generation start karo
    background_tasks.add_task(run_environment_generation, session_id, req.prompt)
    
    return {
        "session_id": session_id,
        "status": "generation_started",
        "message": "Environment generation shuru ho gayi. MQTT se progress milegi."
    }


async def run_environment_generation(session_id: str, prompt: str):
    """
    Background task — Environment generation with 4 stages
    Har second MQTT pe progress publish hogi
    
    4 Stages (25% each):
    1. Analyzing your prompt (0-25%)
    2. Generating environment (25-50%)
    3. Optimizing for VR (50-75%)
    4. Finalizing experience (75-100%)
    """
    
    stages = [
        {"number": 1, "label": "Analyzing your prompt", "key": "analyzing"},
        {"number": 2, "label": "Generating environment", "key": "generating_environment"},
        {"number": 3, "label": "Optimizing for VR", "key": "optimizing_vr"},
        {"number": 4, "label": "Finalizing experience", "key": "finalizing"},
    ]
    
    # Track active task for cancellation
    active_tasks[session_id] = True
    
    generator = EnvironmentGenerator()
    
    try:
        for stage in stages:
            stage_start = (stage["number"] - 1) * 25  # 0, 25, 50, 75
            stage_end = stage["number"] * 25           # 25, 50, 75, 100
            
            # Stage 2,3,4 ka start previous stage ka end hai — skip karo duplicate
            actual_start = stage_start if stage["number"] == 1 else stage_start + 1
            
            for progress in range(actual_start, stage_end + 1):
                # Check if user ne cancel kiya
                if session_id not in active_tasks or not active_tasks[session_id]:
                    # Cancellation event publish karo
                    publish_event(f"vrapp/{session_id}/progress/status", {
                        "session_id": session_id,
                        "status": "cancelled",
                        "message": "User ne generation cancel kar di",
                        "progress_at_cancel": progress
                    })
                    
                    # Session state update karo
                    session = get_session_safe(session_id)
                    if session:
                        session["state"] = SessionState.CANCELLED
                        session["progress"] = progress
                        save_session(session_id, session)
                    return
                
                # Progress event publish karo — har second
                publish_event(f"vrapp/{session_id}/progress", {
                    "session_id": session_id,
                    "progress": progress,
                    "stage": stage["key"],
                    "stage_label": stage["label"],
                    "stage_number": stage["number"],
                    "total_stages": 4,
                })
                
                # Session state update karo
                session = get_session_safe(session_id)
                if session is None:
                    return
                session["progress"] = progress
                session["current_stage"] = stage["number"]
                save_session(session_id, session)
                
                # 1 second wait — real scenario mein actual processing hogi
                await asyncio.sleep(1)
        
        # Generation complete — environment JSON create karo
        # Abhi static JSON de rahe hain, baad mein AI se generate hoga
        environment_json = generator.generate_static_environment(prompt)
        
        # Session update karo with environment data
        session = get_session_safe(session_id)
        if session is None:
            return
        session["state"] = SessionState.GENERATED
        session["progress"] = 100
        session["environment_json"] = environment_json
        save_session(session_id, session)
        
        # Complete event publish karo
        publish_event(f"vrapp/{session_id}/progress/status", {
            "session_id": session_id,
            "status": "complete",
            "message": "Environment ready hai! VR connection start karo.",
        })
        
    except Exception as e:
        # Error event publish karo
        publish_event(f"vrapp/{session_id}/progress/status", {
            "session_id": session_id,
            "status": "error",
            "message": str(e),
        })
    finally:
        # Cleanup
        active_tasks.pop(session_id, None)


@app.post("/api/cancel-generation")
async def cancel_generation(req: StopRequest):
    """
    User ne Stop button press kiya → Generation cancel karo
    """
    if req.session_id in active_tasks:
        active_tasks[req.session_id] = False
        return {"status": "cancelling", "message": "Generation cancel ho rahi hai..."}
    
    raise HTTPException(status_code=404, detail="No active generation found")

# ============================================================
# SCREEN 2: VR Connection APIs
# ============================================================

@app.post("/api/connect-vr")
async def connect_vr(req: ConnectVRRequest):
    """
    Step 2: Mobile app Connect button press karega
    - Bluetooth address + IP address backend ko jayega
    - MQTT se VR device ko connection request jayega
    - VR matching karega aur results bhejega
    """
    session = get_session(req.session_id)
    
    if session["state"] not in [SessionState.GENERATED, SessionState.CONNECTING]:
        raise HTTPException(
            status_code=400, 
            detail="Environment generate nahi hua ya session already active hai."
        )
    
    # Session mein device info save karo
    session["state"] = SessionState.CONNECTING
    session["bluetooth_address"] = req.bluetooth_address
    session["ip_address"] = req.ip_address
    save_session(req.session_id, session)
    
    # VR ko connection request bhejo MQTT se
    publish_event(f"vrapp/{req.session_id}/connection/request", {
        "session_id": req.session_id,
        "bluetooth_address": req.bluetooth_address,
        "ip_address": req.ip_address,
        "action": "match_devices",
    })
    
    return {
        "status": "connecting",
        "message": "VR headset ko connection request bhej di. VR app start karo."
    }


@app.get("/api/connection-info/{session_id}")
async def get_connection_info(session_id: str):
    """
    VR headset yeh API call karega jab user VR app start karega
    Isse VR ko pata chalega ki kis Bluetooth/IP se match karna hai
    """
    session = get_session(session_id)
    
    return {
        "session_id": session_id,
        "bluetooth_address": session.get("bluetooth_address"),
        "ip_address": session.get("ip_address"),
        "environment_json": session.get("environment_json"),
        "session_duration_seconds": session.get("session_duration_seconds"),
    }


@app.post("/api/stop-connection")
async def stop_connection(req: StopRequest):
    """
    User ne VR connection ke time Stop button press kiya
    VR ko bhi event jayega
    """
    session = get_session(req.session_id)
    session["state"] = SessionState.CANCELLED
    save_session(req.session_id, session)
    
    # VR ko stop event bhejo
    publish_event(f"vrapp/{req.session_id}/connection/stop", {
        "session_id": req.session_id,
        "reason": "user_not_interested",
        "message": "User not interested this time",
    })
    
    return {"status": "stopped", "message": "Connection cancelled"}

# ============================================================
# SCREEN 3: Session (Timer) APIs
# ============================================================

@app.post("/api/start-session/{session_id}")
async def start_session(session_id: str, background_tasks: BackgroundTasks):
    """
    Jab VR aur Mobile dono connected ho jayein tab session start hoga
    - Timer start hoga
    - MQTT se har second timer sync hoga dono side pe
    """
    session = get_session(session_id)
    
    if session["state"] != SessionState.CONNECTED:
        raise HTTPException(status_code=400, detail="VR connected nahi hai abhi")
    
    session["state"] = SessionState.SESSION_ACTIVE
    session["session_start_time"] = int(time.time())
    session["timer_elapsed"] = 0
    session["is_paused"] = False
    save_session(session_id, session)
    
    # Background mein timer sync chalao
    background_tasks.add_task(run_session_timer, session_id)
    
    return {"status": "session_started", "message": "Session shuru ho gaya!"}


async def run_session_timer(session_id: str):
    """
    Session timer — har second MQTT pe sync event
    Internet loss pe pause, wapas aane pe resume
    
    Wall-clock time use karta hai — asyncio.sleep drift nahi hoga
    pause_duration Redis mein persist hota hai — server restart pe bhi safe
    """
    pause_event_sent = False  # Spam prevention — sirf ek baar pause event bhejo
    pause_started_at = 0      # Jab pause hua, us time ka timestamp
    
    try:
        while True:
            session = get_session_safe(session_id)
            
            # Session deleted ya nahi mili
            if session is None:
                print(f"Session {session_id} not found in Redis. Timer stopping.")
                break
            
            # Redis se total_pause_duration load karo (server restart pe persist rehta hai)
            total_pause_duration = session.get("total_pause_duration", 0)
            
            # Check: session stop/complete hua?
            if session["state"] in [
                SessionState.SESSION_STOPPED, 
                SessionState.SESSION_COMPLETED
            ]:
                break
            
            # Check: paused hai?
            if session.get("is_paused", False):
                # Pause start time record karo (sirf pehli baar)
                if not pause_event_sent:
                    pause_started_at = int(time.time())
                    publish_event(f"vrapp/{session_id}/session/pause", {
                        "session_id": session_id,
                        "status": "paused",
                        "reason": "network_or_app_issue",
                        "elapsed": session["timer_elapsed"],
                    })
                    pause_event_sent = True
                await asyncio.sleep(1)
                continue
            
            # Pause se resume hua — pause duration add karo aur Redis mein save karo
            if pause_event_sent:
                if pause_started_at > 0:
                    total_pause_duration += int(time.time()) - pause_started_at
                    session["total_pause_duration"] = total_pause_duration
                    save_session(session_id, session)
                    pause_started_at = 0
                pause_event_sent = False
            
            total_seconds = session["session_duration_seconds"]
            start_time = session.get("session_start_time", int(time.time()))
            
            # Wall-clock elapsed = (current time - start time - total pause duration)
            elapsed = int(time.time()) - start_time - total_pause_duration
            elapsed = max(0, min(elapsed, total_seconds))  # Clamp 0 to total
            
            # Timer complete check
            if elapsed >= total_seconds:
                session["state"] = SessionState.SESSION_COMPLETED
                session["timer_elapsed"] = total_seconds
                save_session(session_id, session)
                
                publish_event(f"vrapp/{session_id}/session/complete", {
                    "session_id": session_id,
                    "status": "completed",
                    "message": "Session complete ho gaya!",
                    "total_seconds": total_seconds,
                })
                break
            
            # Timer sync event publish karo
            publish_event(f"vrapp/{session_id}/session/timer", {
                "session_id": session_id,
                "elapsed_seconds": elapsed,
                "total_seconds": total_seconds,
                "remaining_seconds": total_seconds - elapsed,
                "is_paused": False,
            })
            
            # Redis mein bhi update karo (app-resumed ke liye)
            session["timer_elapsed"] = elapsed
            save_session(session_id, session)
            
            await asyncio.sleep(1)
            
    except Exception as e:
        print(f"Timer error for session {session_id}: {e}")


@app.post("/api/stop-session")
async def stop_session(req: StopRequest):
    """
    User ne session ke beech mein Stop button press kiya
    - Timer ruk jayega
    - VR ko popup event jayega
    - Dono side pe session end hoga
    """
    session = get_session(req.session_id)
    session["state"] = SessionState.SESSION_STOPPED
    session["is_paused"] = True
    save_session(req.session_id, session)
    
    # VR ko stop event bhejo
    publish_event(f"vrapp/{req.session_id}/session/stop", {
        "session_id": req.session_id,
        "reason": req.reason,
        "message": "Mobile side Stop this session",
        "final_elapsed": session.get("timer_elapsed", 0),
    })
    
    return {
        "status": "session_stopped",
        "elapsed": session.get("timer_elapsed", 0)
    }

# ============================================================
# Heartbeat & Network Monitoring APIs
# ============================================================

@app.post("/api/heartbeat/{session_id}")
async def heartbeat(session_id: str, device: str = "mobile"):
    """
    Har 3 second mobile/VR yeh call karega
    Agar 10 second tak heartbeat nahi aayi → device disconnected
    """
    # Session exist check — agar expire ho gayi to silently ignore
    session = get_session_safe(session_id)
    if session is None:
        return {"status": "session_expired", "device": device}
    
    key = f"heartbeat:{session_id}:{device}"
    redis_client.set(key, int(time.time()))
    redis_client.expire(key, 15)  # 15 sec expiry
    
    return {"status": "ok", "device": device}


@app.get("/api/session-status/{session_id}")
async def get_session_status(session_id: str):
    """
    Session ka current status + stage info return karo
    App reopen hone pe bhi yeh call hota hai
    """
    session = get_session(session_id)
    
    # 4 stages ka label mapping
    stage_labels = {
        1: "Analyzing your prompt",
        2: "Generating environment",
        3: "Optimizing for VR",
        4: "Finalizing experience",
    }
    
    current_stage = session.get("current_stage", 1)
    
    return {
        "session_id": session_id,
        "state": session["state"],
        "progress": session.get("progress", 0),
        "current_stage": current_stage,
        "current_stage_label": stage_labels.get(current_stage, "Unknown"),
        "total_stages": 4,
        "stages": [
            {"stage": 1, "label": "Analyzing your prompt", "completed": session.get("progress", 0) >= 25},
            {"stage": 2, "label": "Generating environment", "completed": session.get("progress", 0) >= 50},
            {"stage": 3, "label": "Optimizing for VR", "completed": session.get("progress", 0) >= 75},
            {"stage": 4, "label": "Finalizing experience", "completed": session.get("progress", 0) >= 100},
        ],
        "timer_elapsed": session.get("timer_elapsed", 0),
        "total_seconds": session.get("session_duration_seconds", 0),
        "is_paused": session.get("is_paused", False),
        "mobile_connected": session.get("mobile_connected", True),
        "vr_connected": session.get("vr_connected", False),
    }


@app.post("/api/app-resumed/{session_id}")
async def app_resumed(session_id: str):
    """
    Jab user app kill karke wapas open karega
    - Mobile connected mark karo
    - Agar VR bhi connected hai → timer resume karo
    - Agar VR disconnected hai → paused rehega, heartbeat_monitor handle karega
    """
    session = get_session(session_id)
    
    if session["state"] == SessionState.SESSION_ACTIVE or session["state"] == SessionState.SESSION_PAUSED:
        session["state"] = SessionState.SESSION_ACTIVE
        session["mobile_connected"] = True
        
        # Resume SIRF tab karo jab VR bhi connected ho
        # Agar VR disconnected hai → paused rehega
        if session.get("vr_connected", False):
            session["is_paused"] = False
            
            # Resume event bhejo dono side pe
            publish_event(f"vrapp/{session_id}/session/resume", {
                "session_id": session_id,
                "status": "resumed",
                "elapsed_seconds": session["timer_elapsed"],
                "message": "Mobile app wapas aaya. Timer resume.",
            })
        # else: VR still disconnected — heartbeat_monitor will resume when VR reconnects
        
        save_session(session_id, session)
        
        return {
            "status": "resumed" if session.get("vr_connected") else "waiting_for_vr",
            "state": SessionState.SESSION_ACTIVE,
            "timer_elapsed": session["timer_elapsed"],
            "is_paused": session["is_paused"],
            "go_to_screen": "player"  # Direct player screen pe jao
        }
    
    return {
        "status": session["state"],
        "go_to_screen": "home"  # Home pe jao
    }

# ============================================================
# MQTT Message Handlers (VR se aane wale events)
# ============================================================

def setup_mqtt_handlers():
    """MQTT pe subscribe karo VR se aane wale events ke liye"""
    
    def _check_and_publish_ready(session_id: str, session: dict):
        """Helper: Dono match ho gaye to ready event bhejo"""
        if session.get("bt_matched") and session.get("ip_matched"):
            if session["state"] != SessionState.CONNECTED:  # Duplicate check prevent
                session["state"] = SessionState.CONNECTED
                session["vr_connected"] = True
                
                publish_event(f"vrapp/{session_id}/connection/ready", {
                    "session_id": session_id,
                    "status": "all_matched",
                    "message": "VR headset connected! Session start karne ke liye ready.",
                })
        save_session(session_id, session)
    
    def on_bt_match(client, userdata, msg):
        """VR ne Bluetooth match confirm kiya"""
        data = json.loads(msg.payload)
        session_id = data["session_id"]
        session = get_session_safe(session_id)
        if session is None:
            return
        session["bt_matched"] = data.get("status") == "matched"
        _check_and_publish_ready(session_id, session)
    
    def on_ip_match(client, userdata, msg):
        """VR ne IP address match confirm kiya"""
        data = json.loads(msg.payload)
        session_id = data["session_id"]
        session = get_session_safe(session_id)
        if session is None:
            return
        session["ip_matched"] = data.get("status") == "matched"
        _check_and_publish_ready(session_id, session)
    
    def on_vr_heartbeat(client, userdata, msg):
        """VR side ka heartbeat — internet check"""
        try:
            data = json.loads(msg.payload)
            session_id = data["session_id"]
            redis_client.set(f"heartbeat:{session_id}:vr", int(time.time()))
            redis_client.expire(f"heartbeat:{session_id}:vr", 15)
        except Exception as e:
            print(f"Heartbeat parse error: {e}")
    
    def on_network_disconnect(client, userdata, msg):
        """Kisi device ka network gaya"""
        try:
            data = json.loads(msg.payload)
            session_id = data["session_id"]
            
            session = get_session_safe(session_id)
            if session is None:
                return
            
            session["is_paused"] = True
            
            if data.get("device") == "mobile":
                session["mobile_connected"] = False
            elif data.get("device") == "vr":
                session["vr_connected"] = False
            
            save_session(session_id, session)
            
            # Dono side pe "please wait" event bhejo
            publish_event(f"vrapp/{session_id}/session/pause", {
                "session_id": session_id,
                "status": "paused",
                "reason": f"{data.get('device', 'unknown')} network lost",
                "message": "Please wait... Reconnecting",
            })
        except Exception as e:
            print(f"Network disconnect handler error: {e}")
    
    # Subscribe to VR events
    mqtt.subscribe("vrapp/+/connection/bt_match", on_bt_match)
    mqtt.subscribe("vrapp/+/connection/ip_match", on_ip_match)
    mqtt.subscribe("vrapp/+/heartbeat", on_vr_heartbeat)
    mqtt.subscribe("vrapp/+/network/status", on_network_disconnect)


# ============================================================
# Background Heartbeat Monitor
# ============================================================

# Track karo kon already disconnected notify ho chuka hai — spam prevention
_notified_disconnects = set()

async def heartbeat_monitor():
    """
    Background task — har 5 second check karo ki devices connected hain ya nahi
    Agar 10 sec se zyada heartbeat nahi aayi → pause karo
    Jab heartbeat wapas aaye → device reconnected mark karo → dono connected = resume
    """
    while True:
        try:
            # Sab active sessions check karo
            for key in redis_client.scan_iter("session:*"):
                session_data = redis_client.get(key)
                if not session_data:
                    continue
                    
                session = json.loads(session_data)
                session_id = session["session_id"]
                
                if session["state"] != SessionState.SESSION_ACTIVE:
                    # Agar session active nahi hai, notification flags clean karo
                    _notified_disconnects.discard(f"{session_id}:mobile")
                    _notified_disconnects.discard(f"{session_id}:vr")
                    continue
                
                now = int(time.time())
                session_changed = False
                
                # ---- Mobile heartbeat check ----
                mobile_key = f"{session_id}:mobile"
                mobile_hb = redis_client.get(f"heartbeat:{session_id}:mobile")
                if mobile_hb and (now - int(mobile_hb)) > 10:
                    # Mobile disconnected
                    if mobile_key not in _notified_disconnects:
                        session["is_paused"] = True
                        session["mobile_connected"] = False
                        session_changed = True
                        
                        publish_event(f"vrapp/{session_id}/network/status", {
                            "session_id": session_id,
                            "device": "mobile",
                            "status": "disconnected",
                        })
                        _notified_disconnects.add(mobile_key)
                else:
                    # Mobile heartbeat fresh — reconnected
                    if mobile_key in _notified_disconnects:
                        session["mobile_connected"] = True
                        session_changed = True
                    _notified_disconnects.discard(mobile_key)
                
                # ---- VR heartbeat check ----
                vr_key = f"{session_id}:vr"
                vr_hb = redis_client.get(f"heartbeat:{session_id}:vr")
                if vr_hb and (now - int(vr_hb)) > 10:
                    # VR disconnected
                    if vr_key not in _notified_disconnects:
                        session["is_paused"] = True
                        session["vr_connected"] = False
                        session_changed = True
                        
                        publish_event(f"vrapp/{session_id}/network/status", {
                            "session_id": session_id,
                            "device": "vr",
                            "status": "disconnected",
                        })
                        _notified_disconnects.add(vr_key)
                else:
                    # VR heartbeat fresh — reconnected
                    if vr_key in _notified_disconnects:
                        session["vr_connected"] = True
                        session_changed = True
                    _notified_disconnects.discard(vr_key)
                
                # ---- RESUME CHECK: Dono devices connected → unpause ----
                if session.get("is_paused") and session.get("mobile_connected") and session.get("vr_connected"):
                    session["is_paused"] = False
                    session_changed = True
                    
                    publish_event(f"vrapp/{session_id}/session/resume", {
                        "session_id": session_id,
                        "status": "resumed",
                        "elapsed_seconds": session.get("timer_elapsed", 0),
                        "message": "Both devices reconnected. Timer resumed.",
                    })
                
                if session_changed:
                    save_session(session_id, session)
                    
        except Exception as e:
            print(f"Heartbeat monitor error: {e}")
        
        await asyncio.sleep(5)


# ============================================================
# App Startup & Shutdown (Lifespan — FastAPI recommended pattern)
# ============================================================

@asynccontextmanager
async def lifespan(app):
    """App lifecycle — startup aur shutdown dono handle karo"""
    # STARTUP
    mqtt.connect()
    setup_mqtt_handlers()
    # Heartbeat monitor background mein chalao
    monitor_task = asyncio.create_task(heartbeat_monitor())
    print("✅ Server started. MQTT connected. Ready to go!")
    
    yield  # App chal rahi hai
    
    # SHUTDOWN
    monitor_task.cancel()
    mqtt.disconnect()
    print("🛑 Server shutdown. MQTT disconnected.")

# Lifespan ko app pe set karo (defined after all dependencies)
app.router.lifespan_context = lifespan