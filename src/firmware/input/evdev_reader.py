"""
Pure Python Standard Library Linux Event Reader (Zero External Dependencies)
Uses select() and struct.unpack('qqHHi') to read /dev/input/event* nodes.
No 'evdev' pip package required!
"""
import os
import select
import struct
import threading
import time

# Architecture-adaptive Linux kernel input_event structure
# 64-bit kernel (aarch64) uses 24-byte struct (8 sec, 8 usec, 2 type, 2 code, 4 val)
# 32-bit kernel (armhf) uses 16-byte struct (4 sec, 4 usec, 2 type, 2 code, 4 val)
EVENT_FORMAT_64 = "=qqHHi"
EVENT_SIZE_64 = 24
EVENT_FORMAT_32 = "=iiHHi"
EVENT_SIZE_32 = 16

# Standard Linux Event Types
EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
EV_ABS = 0x03

# Codes
REL_X     = 0x00
REL_Y     = 0x01
REL_WHEEL = 0x08
REL_DIAL  = 0x07

ABS_X              = 0x00
ABS_Y              = 0x01
ABS_MT_SLOT        = 0x2f
ABS_MT_TOUCH_MAJOR = 0x30
ABS_MT_POSITION_X  = 0x35
ABS_MT_POSITION_Y  = 0x36
ABS_MT_TRACKING_ID = 0x39

BTN_TOUCH = 0x14a

class RawInputEvent:
    __slots__ = ("sec", "usec", "type", "code", "value")
    def __init__(self, sec, usec, ev_type, code, value):
        self.sec = sec
        self.usec = usec
        self.type = ev_type
        self.code = code
        self.value = value

class PureInputReader:
    def __init__(self, device_paths: dict, on_event_callback):
        self.device_paths = device_paths
        self.callback = on_event_callback
        self.fds = {}
        self._running = True
        self._thread = None

    def start(self):
        self._open_devices()
        self._thread = threading.Thread(target=self._poll_loop, daemon=True)
        self._thread.start()

    def _open_devices(self):
        for name, path in self.device_paths.items():
            if not os.path.exists(path):
                print(f"[!] Path {path} not found for {name}")
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                self.fds[fd] = (name, path)
                print(f"[+] Attached {name} -> {path} (fd: {fd})")
            except Exception as e:
                print(f"[-] Could not open {path}: {e}")

    def _poll_loop(self):
        while self._running:
            if not self.fds:
                self._open_devices()
                time.sleep(2)
                continue

            try:
                r, _, _ = select.select(list(self.fds.keys()), [], [], 0.5)
                for fd in r:
                    name, path = self.fds[fd]
                    try:
                        data = os.read(fd, 24 * 32)
                        if not data:
                            continue

                        # Check if data aligns with 24-byte chunks
                        if len(data) >= 24 and len(data) % 24 == 0:
                            count = len(data) // 24
                            for i in range(count):
                                chunk = data[i * 24 : (i + 1) * 24]
                                sec, usec, ev_type, code, val = struct.unpack(EVENT_FORMAT_64, chunk)
                                event = RawInputEvent(sec, usec, ev_type, code, val)
                                self.callback(name, event)
                        elif len(data) >= 16 and len(data) % 16 == 0:
                            count = len(data) // 16
                            for i in range(count):
                                chunk = data[i * 16 : (i + 1) * 16]
                                sec, usec, ev_type, code, val = struct.unpack(EVENT_FORMAT_32, chunk)
                                event = RawInputEvent(sec, usec, ev_type, code, val)
                                self.callback(name, event)
                    except BlockingIOError:
                        pass
                    except OSError as e:
                        print(f"[-] Device {name} error: {e}")
                        os.close(fd)
                        del self.fds[fd]
            except Exception as e:
                time.sleep(0.1)

    def stop(self):
        self._running = False
        for fd in list(self.fds.keys()):
            try: os.close(fd)
            except Exception: pass
        self.fds.clear()
