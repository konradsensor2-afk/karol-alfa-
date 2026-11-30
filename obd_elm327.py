"""Komunikacja z interfejsem ELM327 (USB / Bluetooth przez port COM)."""
import re
import threading
import time

from obd_pids import decode_pid, decode_readiness
from obd_dtc import decode_dtc_response


class OBDError(Exception):
    pass


class SerialTransport:
    """Połączenie przez port szeregowy (pyserial)."""

    def __init__(self, port, baud=38400, timeout=3.0):
        try:
            import serial  # pyserial
        except ImportError as exc:
            raise OBDError("Brak biblioteki pyserial. Zainstaluj: pip install pyserial") from exc
        self.timeout = timeout
        try:
            self.ser = serial.Serial(port, baud, timeout=0.1)
        except Exception as exc:
            raise OBDError(f"Nie można otworzyć portu {port}: {exc}") from exc

    def write(self, data):
        self.ser.reset_input_buffer()
        self.ser.write(data)
        self.ser.flush()

    def read_until_prompt(self):
        buf = b""
        end = time.time() + self.timeout
        while time.time() < end:
            chunk = self.ser.read(256)
            if chunk:
                buf += chunk
                if b">" in buf:
                    break
        if b">" not in buf:
            raise OBDError("Brak odpowiedzi z interfejsu (timeout)")
        return buf.decode("ascii", errors="ignore")

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass


def list_serial_ports():
    try:
        from serial.tools import list_ports
        return [p.device for p in list_ports.comports()]
    except Exception:
        return []


_ERRORS = ("UNABLE TO CONNECT", "BUS INIT", "CAN ERROR", "BUS ERROR",
           "FB ERROR", "DATA ERROR", "STOPPED", "ERROR")


class ELM327:
    def __init__(self, transport):
        self.t = transport
        self.lock = threading.Lock()
        self.protocol = ""
        self.is_can = True
        self.version = ""

    # --- niski poziom ------------------------------------------------------
    def send(self, cmd):
        """Wysyła komendę, zwraca listę linii odpowiedzi (bez echa i '>')."""
        with self.lock:
            self.t.write((cmd + "\r").encode("ascii"))
            raw = self.t.read_until_prompt()
        lines = []
        for line in re.split(r"[\r\n]+", raw.replace(">", "")):
            line = line.strip()
            if not line or line.upper() == cmd.upper() or line.startswith("SEARCHING"):
                continue
            lines.append(line)
        return lines

    def query(self, cmd):
        """Komenda OBD -> lista ładunków (list bajtów), jedna na odpowiadający sterownik."""
        lines = self.send(cmd)
        text = " ".join(lines).upper()
        if "NO DATA" in text or not lines:
            return []
        for err in _ERRORS:
            if err in text:
                raise OBDError(f"Błąd interfejsu: {text}")
        return self._assemble(lines)

    @staticmethod
    def _assemble(lines):
        """Składa odpowiedzi wieloramkowe CAN (format '0: ...', '1: ...')."""
        payloads = []
        multi = []
        for line in lines:
            clean = line.replace(" ", "")
            m = re.match(r"^([0-9A-F]):(.*)$", clean, re.I)
            if m:
                multi.append(m.group(2))
                continue
            if re.fullmatch(r"[0-9A-F]{3}", clean, re.I):
                continue  # długość komunikatu przed ramkami
            if re.fullmatch(r"[0-9A-F]+", clean, re.I):
                payloads.append(bytes.fromhex(clean if len(clean) % 2 == 0 else clean[:-1]))
        if multi:
            joined = "".join(multi)
            if len(joined) % 2:
                joined = joined[:-1]
            payloads.insert(0, bytes.fromhex(joined))
        return [list(p) for p in payloads]

    # --- inicjalizacja -----------------------------------------------------
    def initialize(self):
        self.send("ATZ")
        time.sleep(0.5)
        ver = self.send("ATI")
        self.version = ver[-1] if ver else "ELM327"
        for cmd in ("ATE0", "ATL0", "ATS0", "ATH0", "ATAT1", "ATSP0"):
            self.send(cmd)
        res = self.query("0100")
        if not res:
            raise OBDError("Samochód nie odpowiada. Sprawdź zapłon i podłączenie.")
        dpn = self.send("ATDPN")
        code = dpn[-1].replace("A", "") if dpn else "6"
        self.protocol = code
        self.is_can = code[-1:].upper() in "6789ABC"
        return True

    def protocol_name(self):
        names = {
            "1": "SAE J1850 PWM", "2": "SAE J1850 VPW", "3": "ISO 9141-2",
            "4": "ISO 14230-4 KWP (5 baud)", "5": "ISO 14230-4 KWP (szybki)",
            "6": "ISO 15765-4 CAN 11/500", "7": "ISO 15765-4 CAN 29/500",
            "8": "ISO 15765-4 CAN 11/250", "9": "ISO 15765-4 CAN 29/250",
        }
        return names.get(self.protocol, f"protokół {self.protocol}")

    # --- funkcje diagnostyczne ---------------------------------------------
    def read_pid(self, pid):
        res = self.query("01" + pid)
        for data in res:
            if len(data) >= 2 and data[0] == 0x41 and data[1] == int(pid, 16):
                return decode_pid(pid, data[2:])
        return None

    def read_pids(self, pids):
        out = {}
        for pid in pids:
            try:
                out[pid] = self.read_pid(pid)
            except OBDError:
                out[pid] = None
        return out

    def supported_pids(self):
        supported = set()
        for base in (0x00, 0x20, 0x40):
            try:
                res = self.query(f"01{base:02X}")
            except OBDError:
                break
            if not res:
                break
            data = res[0][2:6]
            if len(data) < 4:
                break
            bits = int.from_bytes(bytes(data), "big")
            for i in range(32):
                if bits & (1 << (31 - i)):
                    supported.add(f"{base + i + 1:02X}")
            if f"{base + 0x20:02X}" not in supported:
                break
        return supported

    def read_dtc(self):
        """Zwraca (zapisane, oczekujące, stałe) listy kodów."""
        stored = decode_dtc_response(self.query("03"), self.is_can)
        pending = decode_dtc_response(self.query("07"), self.is_can)
        try:
            permanent = decode_dtc_response(self.query("0A"), self.is_can)
        except OBDError:
            permanent = []
        return stored, pending, permanent

    def clear_dtc(self):
        lines = self.send("04")
        text = " ".join(lines).upper()
        return "44" in text.replace(" ", "")

    def read_vin(self):
        res = self.query("0902")
        for data in res:
            if len(data) > 3 and data[0] == 0x49 and data[1] == 0x02:
                chars = bytes(b for b in data[3:] if 32 < b < 127).decode("ascii")
                if len(chars) >= 17:
                    return chars[-17:]
                return chars
        return None

    def read_ecu_name(self):
        try:
            res = self.query("090A")
        except OBDError:
            return None
        for data in res:
            if len(data) > 3 and data[0] == 0x49:
                return bytes(b for b in data[3:] if 32 < b < 127).decode("ascii").strip() or None
        return None

    def read_readiness(self):
        res = self.query("0101")
        for data in res:
            if len(data) >= 6 and data[0] == 0x41 and data[1] == 0x01:
                return decode_readiness(data[2:6])
        return None

    def read_freeze_frame(self, pids):
        """Odczyt zamrożonej ramki (tryb 02, ramka 00)."""
        out = {}
        try:
            res = self.query("0202")
            dtc = None
            for data in res:
                if len(data) >= 5 and data[0] == 0x42:
                    from obd_dtc import decode_dtc_bytes
                    if data[3] or data[4]:
                        dtc = decode_dtc_bytes(data[3], data[4])
            out["dtc"] = dtc
        except OBDError:
            out["dtc"] = None
        for pid in pids:
            try:
                res = self.query(f"02{pid}00")
            except OBDError:
                continue
            for data in res:
                if len(data) >= 4 and data[0] == 0x42 and data[1] == int(pid, 16):
                    out[pid] = decode_pid(pid, data[3:])
        return out

    def battery_voltage(self):
        try:
            lines = self.send("ATRV")
            return float(lines[-1].upper().replace("V", "")) if lines else None
        except (ValueError, OBDError):
            return None

    def close(self):
        self.t.close()
