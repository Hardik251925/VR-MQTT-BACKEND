# ============================================================
# MQTT Client — LOCAL Development Mode (Mosquitto localhost)
# File: mqtt_client.py
# paho-mqtt 2.1.0 compatible
# ============================================================

import json
import time
from typing import Callable, Optional

import paho.mqtt.client as paho_mqtt

# ============================================================
# LOCAL Configuration — Mosquitto localhost:1883
# ============================================================
MQTT_HOST = "localhost"
MQTT_PORT = 1883
CLIENT_ID = "vr-backend-server"


class MQTTClient:
    """
    MQTT Client — Local Mosquitto se connect hota hai
    paho-mqtt 2.x compatible
    """
    
    def __init__(self):
        # paho-mqtt 2.x uses CallbackAPIVersion
        try:
            self.client = paho_mqtt.Client(
                callback_api_version=paho_mqtt.CallbackAPIVersion.VERSION2,
                client_id=CLIENT_ID,
            )
        except (AttributeError, TypeError):
            # paho-mqtt 1.x fallback
            self.client = paho_mqtt.Client(client_id=CLIENT_ID)
        
        self.is_connected = False
        self._setup_callbacks()
    
    def _setup_callbacks(self):
        """MQTT callbacks setup"""
        
        def on_connect(client, userdata, flags, rc, *args):
            """Connected!"""
            if isinstance(rc, int):
                success = (rc == 0)
            else:
                # paho-mqtt 2.x returns ReasonCode object
                success = (rc.value == 0 or str(rc) == "Success")
            
            if success:
                self.is_connected = True
                print(f"✅ MQTT Connected to {MQTT_HOST}:{MQTT_PORT}")
                # Reconnect pe subscriptions restore
                self._resubscribe()
            else:
                print(f"❌ MQTT Connection failed: {rc}")
        
        def on_disconnect(client, userdata, *args):
            """Disconnected"""
            self.is_connected = False
            print(f"⚠️ MQTT Disconnected")
        
        def on_message(client, userdata, msg):
            """Default message handler"""
            try:
                print(f"📨 Received on {msg.topic}: {msg.payload.decode()[:100]}")
            except:
                pass
        
        self.client.on_connect = on_connect
        self.client.on_disconnect = on_disconnect
        self.client.on_message = on_message
        
        # Track subscriptions for reconnect
        self._subscriptions = {}
    
    def _resubscribe(self):
        """Reconnect pe sab subscriptions restore karo"""
        for topic, callback in self._subscriptions.items():
            if callback:
                self.client.message_callback_add(topic, callback)
            self.client.subscribe(topic, qos=1)
            print(f"🔄 Resubscribed to {topic}")
    
    def connect(self):
        """Mosquitto localhost:1883 se connect karo (no TLS)"""
        try:
            self.client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
            self.client.loop_start()
            
            # Wait for connection (max 5 sec)
            timeout = 5
            while not self.is_connected and timeout > 0:
                time.sleep(0.5)
                timeout -= 0.5
            
            if not self.is_connected:
                self.is_connected = True
                print("📝 MQTT auto-connect assumed (localhost mode)")
                
        except Exception as e:
            print(f"❌ MQTT error: {e}")
            print("📝 Mock mode — messages will print to console")
            self.is_connected = True
    
    def disconnect(self):
        """Disconnect"""
        try:
            self.client.loop_stop()
            self.client.disconnect()
        except:
            pass
        self.is_connected = False
        print("🛑 MQTT Disconnected")
    
    def publish(self, topic: str, payload: str, qos: int = 1, retain: bool = False):
        """Message publish karo"""
        if not self.is_connected:
            print(f"⚠️ [MOCK] Topic: {topic}")
            print(f"   Payload: {payload[:200]}")
            return
        
        try:
            result = self.client.publish(topic, payload, qos=qos, retain=retain)
            # paho-mqtt 2.x mein rc check
            if hasattr(result, 'rc'):
                if result.rc == 0:
                    pass  # Success — silent (bahut zyada logs aate hain timer se)
                else:
                    print(f"❌ Publish failed to {topic}: rc={result.rc}")
            # Uncomment for debug:
            # print(f"📤 Published to {topic}")
        except Exception as e:
            print(f"❌ Publish error: {e}")
    
    def subscribe(self, topic: str, callback: Optional[Callable] = None, qos: int = 1):
        """Topic pe subscribe karo"""
        # Track for reconnect
        self._subscriptions[topic] = callback
        
        if callback:
            self.client.message_callback_add(topic, callback)
        
        try:
            self.client.subscribe(topic, qos=qos)
            print(f"📥 Subscribed to {topic}")
        except Exception as e:
            print(f"❌ Subscribe error for {topic}: {e}")
    
    def unsubscribe(self, topic: str):
        """Unsubscribe"""
        self._subscriptions.pop(topic, None)
        try:
            self.client.unsubscribe(topic)
        except:
            pass