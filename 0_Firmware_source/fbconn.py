# FFEWS - Firebase connection kept open (HTTP/1.1 keep-alive over one TLS socket)
#
# Why: every new HTTPS connection needs ~40 KB of free RAM for the TLS handshake
# (certificate + RSA maths). On an ESP32 without PSRAM that memory is only free
# right after boot. So main.py opens this connection BEFORE the firmware is
# loaded, signs in, and every upload afterwards reuses the same encrypted socket:
# no new handshake, no "ENOMEM / ALLOC_FAILED / PK_INVALID_PUBKEY" errors.
import gc
import time
import socket
import select
import network

try:
    import ssl
except ImportError:
    import tls as ssl

import secrets as S

HOST = S.FIREBASE_URL.split("://", 1)[-1].strip("/")      # xxx.firebasedatabase.app
TIMEOUT_S = 8

sock = None          # the open TLS socket to the Realtime Database
token = None         # Firebase ID token (from early_start or the firmware)
refresh_token = None
token_t = 0
opened = 0           # how many times a TLS connection was opened (shown on the serial)


def _wrap(raw, host):
    try:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.verify_mode = ssl.CERT_NONE
        return ctx.wrap_socket(raw, server_hostname=host)
    except AttributeError:
        return ssl.wrap_socket(raw, server_hostname=host)


def close():
    """Drop the connection without ever blocking (a blocking TLS close on a dead
    link froze the board forever)."""
    global sock
    s, sock = sock, None
    if s is not None:
        try:
            s.setblocking(False)
        except Exception:
            pass
        try:
            s.close()
        except Exception:
            pass
    gc.collect()


def open_db():
    """Open the TLS connection to the database (the memory-hungry step)."""
    global sock, opened
    close()
    ai = socket.getaddrinfo(HOST, 443, 0, socket.SOCK_STREAM)[0][-1]
    raw = socket.socket()
    raw.settimeout(TIMEOUT_S)
    try:
        raw.connect(ai)
        sock = _wrap(raw, HOST)
        try:
            sock.setblocking(True)     # reads are guarded by _wait() instead
        except Exception:
            pass
    except Exception:
        raw.close()
        sock = None
        raise
    opened += 1


def request(method, path, body, auth):
    """One request on the open connection. Returns (status_code, text).
    If the connection is gone it is reopened ONCE here; if that fails the firmware
    counts the failure and, after a few, restarts the board for a fresh connection."""
    if sock is None:
        open_db()
    try:
        return _send(method, path, body, auth)
    except Exception as e:
        print("[fb] request failed:", repr(e))
        close()
        raise


def _wait_out(ms=TIMEOUT_S * 1000):
    """Wait until the connection can take more data; never block forever."""
    p = select.poll()
    p.register(sock, select.POLLOUT)
    ev = p.poll(ms)
    if not ev:
        raise OSError("timeout: Firebase connection not accepting data")
    for _, flags in ev:
        if flags & (select.POLLERR | select.POLLHUP):
            raise OSError("connection closed by Firebase")


def _wait(ms=TIMEOUT_S * 1000):
    """Wait until the server has sent something; never block forever.
    (A dead connection used to freeze the whole loop at 'clock synced'.)"""
    p = select.poll()
    p.register(sock, select.POLLIN)
    ev = p.poll(ms)
    if not ev:
        raise OSError("timeout: no answer from Firebase in %d s" % (ms // 1000))
    for _, flags in ev:
        if flags & (select.POLLERR | select.POLLHUP):
            raise OSError("connection closed by Firebase")


def _write_all(data):
    """Send everything in small pieces without ever blocking: a blocking TLS write
    can wait forever when the ESP32 is short of network buffers."""
    mv = memoryview(data)
    sent = 0
    t0 = time.ticks_ms()
    try:
        sock.setblocking(False)
    except Exception:
        pass
    try:
        while sent < len(mv):
            try:
                n = sock.write(mv[sent:sent + 512])
            except OSError as e:
                if e.args and e.args[0] in (11, 110, 116):
                    n = None
                else:
                    raise
            if n:
                sent += n
                t0 = time.ticks_ms()
            else:
                if time.ticks_diff(time.ticks_ms(), t0) > TIMEOUT_S * 1000:
                    raise OSError("timeout: could not send to Firebase")
                time.sleep_ms(20)
                gc.collect()
    finally:
        try:
            sock.setblocking(True)
        except Exception:
            pass


def _send(method, path, body, auth):
    global sock
    b = body.encode() if isinstance(body, str) else (body or b"")
    head = ("%s /%s.json?auth=%s&print=silent HTTP/1.1\r\nHost: %s\r\n"
            "Content-Type: application/json\r\nContent-Length: %d\r\n"
            "Connection: keep-alive\r\n\r\n") % (method, path.strip("/"), auth, HOST, len(b))
    _write_all(head.encode())
    if b:
        _write_all(b)
    line = _readline()
    if not line:
        raise OSError("connection closed")
    code = int(line.split(None, 2)[1])
    length, chunked, keep = 0, False, True
    while True:
        h = _readline()
        if not h or h == b"\r\n":
            break
        k, _, v = h.decode().partition(":")
        k = k.strip().lower()
        v = v.strip()
        if k == "content-length":
            length = int(v)
        elif k == "transfer-encoding" and "chunked" in v.lower():
            chunked = True
        elif k == "connection" and v.lower() == "close":
            keep = False
    data = b""
    if chunked:
        while True:
            n = int(_readline().strip().split(b";")[0], 16)
            if n == 0:
                _readline()
                break
            data += _read(n)
            _readline()
    elif length:
        data = _read(length)
    if not keep:
        close()
    if code == 204:                  # print=silent: success without a body
        code = 200
    return code, data.decode() if data else ""


def _readline():
    """readline that waits for data (max TIMEOUT_S) instead of failing with EAGAIN."""
    for _ in range(3):
        _wait()
        try:
            return sock.readline()
        except OSError as e:
            if e.args and e.args[0] in (11, 110, 116):     # EAGAIN / ETIMEDOUT
                continue
            raise
    raise OSError("timeout: no answer from Firebase")


def _read(n):
    out = b""
    while len(out) < n:
        _wait()
        try:
            c = sock.read(n - len(out))
        except OSError as e:
            if e.args and e.args[0] in (11, 110, 116):
                continue
            raise
        if not c:
            raise OSError("short read")
        out += c
    return out


def early_start():
    """Called by main.py before the firmware is loaded, while RAM is still free:
    Wi-Fi -> clock -> sign in -> open the database connection."""
    global token, refresh_token, token_t
    w = network.WLAN(network.STA_IF)
    w.active(True)
    if not w.isconnected():
        print("[early] connecting to Wi-Fi", S.WIFI_SSID)
        w.connect(S.WIFI_SSID, S.WIFI_PASSWORD)
        for _ in range(120):            # wait up to 30 s
            if w.isconnected():
                break
            time.sleep_ms(250)
    if not w.isconnected():
        print("[early] no Wi-Fi yet - the firmware will keep trying")
        return
    try:
        import ntptime
        ntptime.settime()
    except Exception as e:
        print("[early] NTP failed:", e)
    for attempt in (1, 2):                 # sign in, one retry
        if token is None:
            _login(attempt)
    gc.collect()
    try:
        open_db()
        # use the new connection at once: a connection first used right after the
        # handshake has proved reliable; the firmware then keeps using it
        if token:
            code, _ = request("PATCH", "health/node01", '{"fw":"2.1.0-mpy"}', token)
            print("[early] database connection open and tested (HTTP %d)" % code)
        else:
            print("[early] database connection open")
    except Exception as e:
        print("[early] database connection failed:", e)


def _login(attempt):
    global token, refresh_token, token_t
    try:
        import ujson
        import urequests as rq
        r = rq.post("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key="
                    + S.FIREBASE_API_KEY,
                    data=ujson.dumps({"email": S.FIREBASE_EMAIL, "password": S.FIREBASE_PASSWORD,
                                      "returnSecureToken": True}),
                    headers={"Content-Type": "application/json"}, timeout=TIMEOUT_S)
        res = r.json()
        r.close()
        if "idToken" in res:
            token, refresh_token, token_t = res["idToken"], res.get("refreshToken"), time.ticks_ms()
            print("[early] Firebase login OK")
        else:
            print("[early] login failed:", res.get("error", {}).get("message", res))
    except Exception as e:
        print("[early] login error (try %d):" % attempt, e)
        time.sleep_ms(1000)
