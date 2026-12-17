# config.py
import os
import sys
from dotenv import load_dotenv

load_dotenv()

REQUIRED_VARS = [
    "WIIM_IP", "TV_IP", "TV_MAC", "LOX_IP", "LOX_UDP_PORT",
    "LOX_USER", "LOX_PASS", "IP_BINDING", "SERVER_UDP_PORT",
    "BEEP_DETECTED", "BEEP_START", "BEEP_END", "SINK_VOL",
    "MIC_VOL", "THRESHOLD_LOW", "THRESHOLD_HIGH", "FUZZY_SCORE"
]

# Validate .env once when Python starts

print("Initializing env variables...")
if not os.path.exists(".env"):
    print(f"❌ CRITICAL ERROR: .env file not found.")
    sys.exit(1)

for var in REQUIRED_VARS:
    if os.getenv(var) is None:
        print(f"❌ CRITICAL ERROR: .env is missing '{var}'!")
        sys.exit(1)

# --- STATIC CONFIG (Read once from .env) ---
WIIM_IP = os.getenv("WIIM_IP")
TV_IP = os.getenv("TV_IP")
TV_MAC = os.getenv("TV_MAC")

LOX_IP = os.getenv("LOX_IP")
LOX_UDP_PORT = int(os.getenv("LOX_UDP_PORT", 5005))
LOX_USER = os.getenv("LOX_USER")
LOX_PASS = os.getenv("LOX_PASS")

IP_BINDING = os.getenv("IP_BINDING", "0.0.0.0")            # "0.0.0.0" Listen on all local interfaces
SERVER_UDP_PORT = int(os.getenv("SERVER_UDP_PORT", 5006))  # Choose any free custom port

BEEP_DETECTED = os.getenv("BEEP_DETECTED")
BEEP_START = os.getenv("BEEP_START")
BEEP_END = os.getenv("BEEP_END")

THRESHOLD_LOW = float(os.getenv("THRESHOLD_LOW", "0.62"))
THRESHOLD_HIGH = float(os.getenv("THRESHOLD_HIGH", "0.98"))
FUZZY_SCORE = int(os.getenv("FUZZY_SCORE", "60"))
MIC_VOL = int(os.getenv("MIC_VOL", "100"))

LOXONE_TO_SINK_VOL = {
    25: 50,   # Exact 9 o'clock        (3 LEDs)
    50: 69,   # Exact 6 o'clock middle (6 LEDs)
    75: 75,   # Exact 3 o'clock        (9 LEDs)
    100: 100  # Full volume           (12 LEDs)
}

# --- SHARED RUNTIME STATE (Live across all modules!) ---
ALEXA_MUTED = False
DEFAULT_VOLUME = 50
CURRENT_VOLUME = DEFAULT_VOLUME   # set to DEFAULT_VOLUME after volume start
os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = "serviceAccountKey.json"
