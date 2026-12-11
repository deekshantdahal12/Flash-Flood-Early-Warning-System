"""
FFEWS - build script: compiles the firmware source (.py) into MicroPython
bytecode (.mpy) for the ESP32.

WHY: the ESP32 normally compiles every .py file in its own RAM at boot.
Compiling the 31 KB firmware used so much memory that the HTTPS connection
to Firebase failed with "[Errno 12] ENOMEM". Compiling on the PC instead
means the board loads ready-made bytecode and keeps that RAM free.

    0_Firmware_source/ffews.py        --mpy-cross-->  1_ESP32_board/ffews.mpy
    0_Firmware_source/dtree_model.py  --mpy-cross-->  1_ESP32_board/dtree_model.mpy

HOW TO RUN (on the PC, not the ESP32):
    Thonny: Tools > Options > Interpreter = "Local Python 3", open this file, press F5
    or a terminal:  python build_mpy.py

Needs: pip install mpy-cross==1.24.1.post3   (installed automatically if missing)
The .mpy format must match the ESP32 firmware: mpy-cross 1.24 makes .mpy v6.3,
which runs on MicroPython v1.23 and newer.
"""
import os
import sys
import subprocess
import hashlib
import time

MPY_CROSS_VERSION = "1.24.1.post3"
HERE = os.path.dirname(os.path.abspath(__file__))
BOARD = os.path.normpath(os.path.join(HERE, "..", "1_ESP32_board"))
SOURCES = ["ffews.py", "fbconn.py", "dtree_model.py"]


def ensure_mpy_cross():
    try:
        import mpy_cross  # noqa: F401
    except ImportError:
        print("mpy-cross not found -> installing mpy-cross==%s ..." % MPY_CROSS_VERSION)
        subprocess.check_call([sys.executable, "-m", "pip", "install", "mpy-cross==" + MPY_CROSS_VERSION])
    out = subprocess.run([sys.executable, "-m", "mpy_cross", "--version"], capture_output=True, text=True)
    return (out.stdout or out.stderr).strip()


def count_code_lines(path):
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"):
                n += 1
    return n


def mpy_header(path):
    with open(path, "rb") as f:
        h = f.read(4)
    # byte 0 = 'M' (magic number of every .mpy file), byte 1 = bytecode format version
    return "magic=%r  bytecode format v%d" % (chr(h[0]), h[1])


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]


def main():
    print("=" * 66)
    print(" FFEWS firmware build:  .py source  ->  .mpy bytecode for the ESP32")
    print("=" * 66)
    print("Compiler :", ensure_mpy_cross())
    print("Source   :", HERE)
    print("Output   :", BOARD)
    print()
    os.makedirs(BOARD, exist_ok=True)
    total_py = total_mpy = 0
    rows = []
    for name in SOURCES:
        src = os.path.join(HERE, name)
        dst = os.path.join(BOARD, name[:-3] + ".mpy")
        if not os.path.exists(src):
            print("!! missing", src)
            continue
        t0 = time.time()
        # -march=xtensawin = ESP32 (Xtensa) target; -O1 strips asserts/docstrings
        r = subprocess.run([sys.executable, "-m", "mpy_cross", "-march=xtensawin", "-O1", "-o", dst, src],
                           capture_output=True, text=True)
        ms = (time.time() - t0) * 1000
        if r.returncode != 0:
            print("!! compile error in", name)
            print(r.stderr)
            sys.exit(1)
        a, b = os.path.getsize(src), os.path.getsize(dst)
        total_py += a
        total_mpy += b
        rows.append((name, count_code_lines(src), a, os.path.basename(dst), b, mpy_header(dst), sha(dst), ms))

    print("%-15s %6s %9s   %-16s %9s %7s" % ("source", "lines", "bytes", "compiled", "bytes", "saved"))
    print("-" * 66)
    for name, lines, a, mname, b, hdr, h, ms in rows:
        print("%-15s %6d %9d   %-16s %9d %6.0f%%" % (name, lines, a, mname, b, (1 - b / a) * 100))
    print("-" * 66)
    print("%-15s %6s %9d   %-16s %9d %6.0f%%" % ("TOTAL", "", total_py, "", total_mpy, (1 - total_mpy / total_py) * 100))
    print()
    for name, lines, a, mname, b, hdr, h, ms in rows:
        print("  %-16s %s  sha256:%s  (%.0f ms)" % (mname, hdr, h, ms))
    print()
    print("Done. Upload these 6 files from 1_ESP32_board to the ESP32 root (/):")
    print("  main.py  ffews.mpy  fbconn.mpy  dtree_model.mpy  config.py  secrets.py")
    print("On boot the board prints the same sha256 so you can prove it runs this build.")


if __name__ == "__main__":
    main()
