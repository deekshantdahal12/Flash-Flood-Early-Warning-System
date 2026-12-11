# Run with F5 in Thonny (press Stop first): proves which compiled files are on the board.
import os, sys, hashlib, binascii
print("MicroPython", sys.version)
for name in ("ffews.mpy", "fbconn.mpy", "dtree_model.mpy"):
    try:
        h = hashlib.sha256()
        with open(name, "rb") as f:
            head = f.read(4)
            h.update(head)
            while True:
                b = f.read(512)
                if not b:
                    break
                h.update(b)
        print("%-16s %6d bytes  magic=%r  bytecode format v%d  sha256:%s" % (
            name, os.stat(name)[6], chr(head[0]), head[1], binascii.hexlify(h.digest()).decode()[:12]))
    except OSError:
        print(name, "MISSING")
