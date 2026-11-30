"""Emulator ELM327 – tryb demo bez samochodu (do testów i prezentacji)."""
import math
import random
import time


class EmulatorTransport:
    """Udaje odpowiedzi ELM327 i sterownika EDC16 Alfy 159 1.9 JTDm (CAN 11/500)."""

    VIN = "ZAR93900000123456"

    def __init__(self):
        self.t0 = time.time()
        self.pending = ""
        self.dtcs = [(0x20, 0x02), (0x04, 0x01)]  # P2002, P0401

    def _rpm(self):
        t = time.time() - self.t0
        return 820 + max(0, 1400 * math.sin(t / 4)) + random.uniform(-15, 15)

    def write(self, data):
        self.pending = data.decode("ascii").strip().upper()

    def _reply(self, cmd):
        if cmd == "ATZ":
            return "ELM327 v1.5"
        if cmd == "ATI":
            return "ELM327 v1.5 (DEMO)"
        if cmd == "ATDPN":
            return "A6"
        if cmd == "ATRV":
            return "14.1V"
        if cmd.startswith("AT"):
            return "OK"
        rpm = self._rpm()
        load = (rpm - 800) / 1500
        if cmd in ("0100", "0120", "0140"):
            return "41" + cmd[2:] + self._bitmap(int(cmd[2:], 16))
        if cmd == "0101":
            return "4101820EE9C0"
        if cmd == "03":
            body = "".join(f"{a:02X}{b:02X}" for a, b in self.dtcs)
            return f"43{len(self.dtcs):02X}{body}" if self.dtcs else "4300"
        if cmd == "07":
            return "4300".replace("43", "47")
        if cmd == "0A":
            return "4A00"
        if cmd == "04":
            self.dtcs = []
            return "44"
        if cmd == "0902":
            hexvin = self.VIN.encode().hex().upper()
            data = "490201" + hexvin
            frames = ["014", "0:" + data[:12]]
            rest = data[12:]
            i = 1
            while rest:
                frames.append(f"{i}:" + rest[:14].ljust(14, "0"))
                rest = rest[14:]
                i += 1
            return "\r".join(frames)
        if cmd == "090A":
            return "490A01" + "ECM-EDC16C39".encode().hex().upper()
        if cmd == "0202":
            return "420200" + "2002"
        if cmd.startswith("02") and len(cmd) == 6:
            pid = cmd[2:4]
            frozen = {"0C": 2140, "0D": 62, "05": 91, "04": 48, "0B": 164, "23": 820}
            val = frozen.get(pid)
            if val is None:
                return "NO DATA"
            return "42" + pid + "00" + self._encode(pid, val)
        if cmd.startswith("01") and len(cmd) == 4:
            pid = cmd[2:]
            values = {
                "0C": rpm,
                "0D": max(0, (rpm - 820) / 30),
                "05": min(90, 60 + (time.time() - self.t0) / 2),
                "0F": 21,
                "0B": 101 + 90 * max(0, load),
                "10": 4 + 30 * max(0, load),
                "04": 18 + 60 * max(0, load),
                "11": 3 + 50 * max(0, load),
                "23": 290 + 900 * max(0, load),
                "2C": max(5, 35 - 30 * max(0, load)),
                "42": 14.1,
                "5C": 84,
            }
            if pid not in values:
                return "NO DATA"
            return "41" + pid + self._encode(pid, values[pid])
        return "?"

    SUPPORTED = {0x01, 0x04, 0x05, 0x0B, 0x0C, 0x0D, 0x0F, 0x10, 0x11, 0x20,
                 0x23, 0x2C, 0x40, 0x42, 0x5C}

    def _bitmap(self, base):
        n = 0
        for i in range(32):
            if base + i + 1 in self.SUPPORTED:
                n |= 1 << (31 - i)
        return f"{n:08X}"

    @staticmethod
    def _encode(pid, v):
        if pid == "0C":
            n = int(v * 4)
            return f"{n >> 8 & 0xFF:02X}{n & 0xFF:02X}"
        if pid in ("05", "0F", "5C"):
            return f"{int(v + 40) & 0xFF:02X}"
        if pid == "0B":
            return f"{int(v) & 0xFF:02X}"
        if pid == "10":
            n = int(v * 100)
            return f"{n >> 8 & 0xFF:02X}{n & 0xFF:02X}"
        if pid in ("04", "11", "2C"):
            return f"{int(v * 255 / 100) & 0xFF:02X}"
        if pid == "23":
            n = int(v * 100 / 10)
            return f"{n >> 8 & 0xFF:02X}{n & 0xFF:02X}"
        if pid == "42":
            n = int(v * 1000)
            return f"{n >> 8 & 0xFF:02X}{n & 0xFF:02X}"
        return f"{int(v) & 0xFF:02X}"

    def read_until_prompt(self):
        time.sleep(0.01)
        return self._reply(self.pending) + "\r\r>"

    def close(self):
        pass
