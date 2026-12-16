"""Linux station-host serial and hidraw inputs using the existing action relay."""
import json
import fcntl
import struct
import logging
import os
import re
import select
import stat
import termios
from threading import Event, Lock, Thread
from uuid import uuid4

logger = logging.getLogger(__name__)
SERIAL_PATH = re.compile(r"/dev/(?:tty(?:USB|ACM|S|AMA)[0-9]+|pts/[0-9]+|serial/by-(?:id|path)/[^/]+)")
HID_PATH = re.compile(r"/dev/hidraw[0-9]+")
SERIAL_TOKEN = re.compile(r"[A-Za-z0-9_.:+-]{1,128}")


def parse_devices(value, default_baud):
    from owrx.station_controls import BAUD_RATES
    devices = json.loads(value or "[]")
    if not isinstance(devices,list) or len(devices)>16:
        raise ValueError("Local controllers must be a JSON array (up to 16 devices)")
    result,paths = [],set()
    for item in devices:
        if not isinstance(item,dict):
            raise ValueError("Invalid local controller")
        kind,path = item.get("type"),item.get("path")
        if not isinstance(path,str) or path in paths:
            raise ValueError("Local controller paths must be unique")
        if kind=="serial" and SERIAL_PATH.fullmatch(path):
            baud = item.get("baud",default_baud)
            if type(baud) is not int or baud not in BAUD_RATES:
                raise ValueError("Invalid local serial baud")
            record = {"type":kind,"path":path,"baud":baud}
        elif kind=="hid" and HID_PATH.fullmatch(path):
            vid,pid = item.get("vendor_id"),item.get("product_id")
            numbered = item.get("numbered_reports",True)
            if not all(type(v) is int and 0<=v<=65535 for v in (vid,pid)) or type(numbered) is not bool:
                raise ValueError("Invalid HID identity or report mode")
            record = {"type":kind,"path":path,"vendor_id":vid,"product_id":pid,"numbered_reports":numbered}
        else:
            raise ValueError("Use a Linux serial device or /dev/hidrawN")
        paths.add(path)
        result.append(record)
    return result


class SerialEvents:
    def __init__(self):
        self.pending = bytearray()
        self.discard = False

    def feed(self,data):
        events = []
        for byte in data:
            if byte==10:
                if not self.discard:
                    token = bytes(self.pending).decode("ascii",errors="replace").strip()
                    if SERIAL_TOKEN.fullmatch(token):
                        events.append("serial:"+token)
                self.pending.clear()
                self.discard = False
            elif not self.discard:
                if len(self.pending)>=256:
                    self.pending.clear()
                    self.discard = True
                else:
                    self.pending.append(byte)
        return events


def open_device(spec):
    path = os.path.realpath(spec["path"])
    pattern = SERIAL_PATH if spec["type"]=="serial" else HID_PATH
    if not pattern.fullmatch(path):
        raise ValueError("Controller path resolves outside supported devices")
    fd = os.open(path,os.O_RDONLY|os.O_NONBLOCK|os.O_NOCTTY|os.O_CLOEXEC)
    try:
        if not stat.S_ISCHR(os.fstat(fd).st_mode):
            raise ValueError("Controller is not a character device")
        if spec["type"]=="serial":
            attrs = termios.tcgetattr(fd)
            attrs[0] = 0
            attrs[1] = 0
            attrs[2] = termios.CLOCAL|termios.CREAD|termios.CS8
            attrs[3] = 0
            attrs[4] = attrs[5] = getattr(termios,"B"+str(spec["baud"]))
            attrs[6][termios.VMIN] = 0
            attrs[6][termios.VTIME] = 0
            termios.tcsetattr(fd,termios.TCSANOW,attrs)
        else:
            # Linux HIDIOCGRAWINFO: u32 bustype, u16 vendor, u16 product.
            # Reject a different device if /dev/hidrawN was renumbered.
            identity = fcntl.ioctl(fd,0x80084803,bytes(8))
            _,vendor,product = struct.unpack("=IHH",identity)
            if (vendor,product)!=(spec["vendor_id"],spec["product_id"]):
                raise ValueError("HID device identity does not match configuration")
        return fd
    except Exception:
        os.close(fd)
        raise


def read_device(spec,stop,emit):
    """Reconnect after removal; do not hold a receiver or relay lock during I/O."""
    last_error = None
    while not stop.is_set():
        fd = None
        try:
            fd = open_device(spec)
            last_error = None
            parser = SerialEvents()
            last_report = {}
            while not stop.is_set():
                if not select.select([fd],[],[],.25)[0]:
                    continue
                try:
                    data = os.read(fd,4096)
                except BlockingIOError:
                    continue
                if not data:
                    raise OSError("Controller disconnected")
                if spec["type"]=="serial":
                    for key in parser.feed(data):
                        emit(key,False)
                else:
                    report,payload = (data[0],data[1:]) if spec["numbered_reports"] else (0,data)
                    key = f'hid:{spec["vendor_id"]}:{spec["product_id"]}:{report}:{payload.hex()}'
                    emit(key,last_report.get(report)==key)
                    last_report[report] = key
        except (OSError,ValueError,termios.error) as exc:
            message = str(exc)
            if message!=last_error:
                logger.warning("Local controller %s: %s",spec["path"],message)
                last_error = message
        finally:
            if fd is not None:
                os.close(fd)
        stop.wait(1)


class LocalCaller:
    def send(self,value):
        if not value.get("invoked",False):
            logger.debug("Local control result: %s",value.get("error"))
        return True


class LocalControlManager:
    """One station device reader per configured input, not one per listener."""
    def __init__(self):
        self.lock = Lock()
        self.sessions = {}
        self.devices = []
        self.mappings = {}
        self.target = ""
        self.stop = Event()
        self.workers = []
        self.caller = LocalCaller()
        self.relay = None

    def register(self,session,address,relay):
        with self.lock:
            self.sessions[session] = address
            self.relay = relay
            self._restart_if_needed()

    def unregister(self,session):
        with self.lock:
            self.sessions.pop(session,None)
            self._restart_if_needed()

    def configure(self,devices,mappings,target):
        with self.lock:
            changed = self.devices!=devices
            self.devices,self.mappings,self.target = devices,mappings,target
            if changed:
                self.stop.set()
                self.workers = []
            self._restart_if_needed()

    def _restart_if_needed(self):
        if not self.sessions or not self.devices:
            self.stop.set()
            self.workers = []
            return
        if self.workers:
            return
        self.stop = Event()
        for spec in self.devices:
            worker = Thread(target=read_device,args=(spec,self.stop,
                lambda key,repeat,stop=self.stop:self.dispatch(key,repeat,stop)),daemon=True,
                name="station-input")
            self.workers.append(worker)
            worker.start()

    def dispatch(self,key,repeat=False,stop=None):
        with self.lock:
            if stop is not None and (stop is not self.stop or stop.is_set()):
                return False
            action = self.mappings.get(key)
            if action is None or repeat and action not in ("tune_up","tune_down","volume_up","volume_down","squelch_up","squelch_down"):
                return False
            candidates = [session for session,address in self.sessions.items()
                          if not self.target or address==self.target]
            # With several clients and no unique target, never tune an arbitrary
            # listener. A single configured target automatically receives events.
            if len(candidates)!=1 or self.relay is None:
                return False
            relay,session = self.relay,candidates[0]
        try:
            relay.invoke(self.caller,session,action,uuid4().hex)
            return True
        except (ValueError,OSError):
            return False


LOCAL_CONTROLS = LocalControlManager()
