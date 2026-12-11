# FFEWS start-up file (runs automatically when the ESP32 boots). Kept tiny on purpose:
# every byte of RAM used here is RAM the Wi-Fi/HTTPS stack cannot use later.
# 1) fbconn.mpy opens the Firebase connection FIRST, while RAM is still free.
# 2) ffews.mpy (ffews.py compiled on the PC by 0_Firmware_source/build_mpy.py) runs the system.
# To show the build fingerprints (sha256), run show_build.py from Thonny.
import gc
import fbconn
try:
    fbconn.early_start()       # Wi-Fi, clock, sign-in, open + test database connection
except Exception as e:
    print("[early] skipped:", e)
gc.collect()
import ffews                   # loads the pre-compiled firmware and starts it
