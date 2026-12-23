"""
gps_tracker.py
--------------
GPS & Vehicle Tracking integration structure for ESP32 + NEO-6M GPS module.

IMPORTANT:
No physical ESP32/NEO-6M hardware is connected during local demonstration.
All sample coordinates returned by `get_simulated_route_points()` are
explicitly labelled as SIMULATED DATA — never represented as live GPS.

To connect real ESP32 + NEO-6M hardware later:
1. Wire NEO-6M TX -> ESP32 GPIO16 (RX2), NEO-6M RX -> ESP32 GPIO17 (TX2), VCC -> 3.3V/5V, GND -> GND.
2. Parse NMEA sentences using the TinyGPS++ library on ESP32.
3. POST JSON payloads periodically to Flask endpoint:
       POST /api/gps/update
       Body: {"donation_code": "FD-DEMO-102", "lat": 12.9741, "lng": 77.6365, "device_id": "ESP32-VAN-01"}
4. Flask stores the incoming coordinates in the `delivery_records` SQLite table
   with tracking_mode = 'esp32' and gps_status = 'ESP32 Hardware Signal Received'.
"""

from datetime import datetime


def interpolate_route(start_lat, start_lng, end_lat, end_lng, steps=8):
    """
    Generate evenly spaced demonstration waypoints between pickup and NGO drop-off.
    Clearly labelled as simulated points for testing the Leaflet.js map UI.
    """
    points = []
    if None in (start_lat, start_lng, end_lat, end_lng):
        return points

    for i in range(steps + 1):
        t = i / steps
        # Slight curve offset so the sample route visually resembles a city road path
        curve = 0.0022 * (4 * t * (1 - t))
        lat = start_lat + (end_lat - start_lat) * t + curve
        lng = start_lng + (end_lng - start_lng) * t - curve * 0.4
        points.append({
            "step": i,
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "label": (
                "Pickup Point (Demo)" if i == 0
                else "NGO Drop-off (Demo)" if i == steps
                else f"Simulated Waypoint {i}"
            ),
            "progress_pct": int(round(t * 100)),
        })
    return points


def validate_esp32_payload(payload):
    """Validate incoming JSON payload from an ESP32 + NEO-6M GPS module."""
    required = ("donation_code", "lat", "lng")
    missing = [field for field in required if field not in payload]
    if missing:
        return False, f"Missing required fields: {', '.join(missing)}", None

    try:
        lat = float(payload["lat"])
        lng = float(payload["lng"])
    except (TypeError, ValueError):
        return False, "Latitude and longitude must be valid numbers.", None

    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return False, "Coordinates are out of valid latitude/longitude bounds.", None

    cleaned = {
        "donation_code": str(payload["donation_code"]).strip(),
        "lat": round(lat, 6),
        "lng": round(lng, 6),
        "device_id": str(payload.get("device_id") or "ESP32-NEO6M").strip(),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    return True, "OK", cleaned


ESP32_SAMPLE_SKETCH = """// Sample Arduino/ESP32 sketch (hardware integration reference)
// Wiring: NEO-6M TX -> ESP32 RX2 (GPIO16), RX -> TX2 (GPIO17)
#include <WiFi.h>
#include <HTTPClient.h>
#include <TinyGPSPlus.h>

const char* WIFI_SSID = "YOUR_WIFI_NAME";
const char* WIFI_PASS = "YOUR_WIFI_PASSWORD";
const char* SERVER_URL = "http://YOUR_LAPTOP_IP:5000/api/gps/update";

TinyGPSPlus gps;
HardwareSerial gpsSerial(2);

void setup() {
  Serial.begin(115200);
  gpsSerial.begin(9600, SERIAL_8N1, 16, 17);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
}

void loop() {
  while (gpsSerial.available() > 0) {
    gps.encode(gpsSerial.read());
  }
  if (gps.location.isUpdated() && WiFi.status() == WL_CONNECTED) {
    HTTPClient http;
    http.begin(SERVER_URL);
    http.addHeader("Content-Type", "application/json");
    String body = "{\\"donation_code\\":\\"FD-DEMO-102\\",\\"lat\\":" +
                  String(gps.location.lat(), 6) + ",\\"lng\\":" +
                  String(gps.location.lng(), 6) + ",\\"device_id\\":\\"ESP32-VAN-01\\"}";
    http.POST(body);
    http.end();
    delay(5000);
  }
}
"""
