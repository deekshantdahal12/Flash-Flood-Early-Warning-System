# =====================================================================
#  FFEWS River Node - configuration (MicroPython, ESP32 DevKit V1)
#  Everything you may need to tune lives in this file.
# =====================================================================

NODE_ID = "node01"          # must match /devices/<uid> in Firebase
FW_VERSION = "2.1.0-mpy"

# ---------------- Pins (same as your original wiring) ----------------
PIN_US_TRIG = 5
PIN_US_ECHO = 19            # Echo pin (sensor on 3V3 = direct wire; on 5 V = 1k/2k divider)
PIN_RAIN_AO = 34            # YL-83 AO        (ADC1 - works with Wi-Fi on)
PIN_SOIL_AO = 35            # capacitive soil (ADC1)
PIN_CONTACT_AO = 32         # contact water-level sensor "S" pin (ADC1)
PIN_FLOW = 27               # YF-S201 signal (5 V -> 10k/20k divider)
PIN_LED_GREEN = 25
PIN_LED_YELLOW = 26
PIN_LED_RED = 33
PIN_BUZZER = 22

# ---------------- 4 alert stages ----------------
#   0 Normal  : green LED
#   1 Watch   : green + slow-blinking yellow, silent
#   2 Warning : yellow LED, short beep every 2 s
#   3 Danger  : red LED, siren (200 ms on / 200 ms off)
STAGES = ("Normal", "Watch", "Warning", "Danger")

# ---------------- Upload timing (ms) ----------------
# Steady: one full reading every 10 s in every stage (also the heartbeat -
# the website shows "Offline" if uploads stop, e.g. the board is unplugged).
# Stage change (up OR down): upload immediately, then every 3 s for 15 s
# (0, 3, 6, 9, 12, 15 s), then back to every 10 s.
CLOUD_MS_BY_STAGE = (10000, 10000, 10000, 10000)   # Normal, Watch, Warning, Danger
BURST_MS = 3000             # interval during the burst after a stage change
BURST_FOR_MS = 15000        # how long the burst lasts
CLOUD_MIN_GAP_MS = 1500     # never upload faster than this, even on rapid changes

# ---------------- Other timing (ms) ----------------
SAMPLE_MS = 200             # 5 Hz sensing + decision (local alarm path)
PRINT_MS = 1000             # live serial read-out
CLEAR_HOLD_MS = 8000        # a lower stage must hold this long before stepping down
WIFI_RETRY_MS = 15000
NTP_RESYNC_MS = 3600000
TOKEN_REFRESH_MS = 50 * 60 * 1000   # ID tokens last 60 min; refresh at 50
BUZZER_TYPE = "active"      # "active" = beeps on plain 3.3 V | "passive" = needs a PWM tone
BUZZER_FREQ = 2700          # tone (Hz) used only when BUZZER_TYPE = "passive"
WARNING_CHIRP = True        # short beep every 2 s in Warning (False = silent)

# ---------------- Ultrasonic geometry ----------------
BASELINE_CM = 23.44         # sensor face -> empty channel bed (new design, measured)
SENSOR_MIN_CM = 2.0         # HC-SR04 blind zone
SENSOR_MAX_CM = 400.0
NOISE_DEADBAND_CM = 0.3     # levels below this = 0 (HC-SR04 rated accuracy is +/-0.3 cm)
US_ACCURACY_CM = 0.3        # HC-SR04 rated accuracy
RATE_NOISE_CM_S = 0.03      # rate of rise below this = 0 (sensor noise)
MAX_BELOW_BED_CM = 2.0      # echo farther than empty bed + 2 cm = stray echo, ignored
MAX_JUMP_CM = 2.0           # level jump bigger than this must repeat 3x before it counts
AUTO_ZERO = True            # measure the empty channel at boot and use it as level 0
AUTO_ZERO_MAX_CM = 3.0      # only if the measurement is within 3 cm of BASELINE_CM (20.44-26.44 cm)
AIR_TEMP_C = 25.0           # speed-of-sound temperature compensation
US_PINGS = 5                # median of N pings per sample
US_FAIL_LIMIT = 10          # consecutive failed samples (~2 s) -> sensor fault

# ---------------- Stage thresholds (prototype scale - calibrate!) ----------------
#                Watch   Warning  Danger
LEVEL_CM      = (1.0,    3.0,     5.0)    # water level crossing these
RATE_CM_S     = (0.10,   0.20,    1.0)    # rising faster than these
FLOW_L_MIN    = (2.0,    5.0,     20.0)
RAIN_RAW      = (3400,   2500,    1200)   # YL-83: LOWER = wetter (4095 = dry)
SOIL_SATURATED_PCT = 85
RATE_WINDOW_MS = 3000       # rate of rise = least-squares slope over this window

# ---------------- Decision mode ----------------
# "hybrid": trained Decision Tree (dtree_model.py) decides, with physical
#           safety floors from the rules (recommended)
# "tree"  : Decision Tree only      "rules": hand-written rules only
# If dtree_model.py is missing, the node falls back to "rules" automatically.
DECISION_MODE = "hybrid"

# ---------------- Calibration (12-bit ADC, 0-4095) ----------------
RAIN_DRY_RAW = 4095
RAIN_WET_RAW = 1200
SOIL_DRY_RAW = 2800         # probe in air
SOIL_WET_RAW = 1250         # probe in a glass of water
CONTACT_WET_RAW = 600       # contact sensor above this = touching water
FLOW_HZ_PER_L_MIN = 7.5     # YF-S201: F(Hz) = 7.5 x Q(L/min)

# ---------------- Cloud ----------------
USE_THREAD = False          # False = uploads in the main loop: uses the least RAM (HTTPS needs ~40 KB).
                            # True = 2nd thread (sensors never pause), only for boards with spare RAM
OFFLINE_BUFFER = 40         # readings kept while offline (small = more RAM left for HTTPS)
FLUSH_BATCH = 5             # buffered readings sent per upload when back online
MEM_ERR_REBOOT = 1          # reboot at the 1st HTTPS out-of-memory error (fresh boot = enough RAM)
TREND_MS = 60000            # 1-minute roll-up for the 6 h / 24 h charts
FAIL_REBOOT = 2             # reboot after 2 failed uploads in a row (new connection)
SIM_FLOW = False            # original build: never simulate flow
