"""Szybki test rdzenia OBD w trybie demo (bez samochodu)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from obd_dtc import describe_dtc  # noqa: E402
from obd_elm327 import ELM327  # noqa: E402
from obd_emulator import EmulatorTransport  # noqa: E402
from obd_pids import LIVE_PIDS  # noqa: E402


def main():
    elm = ELM327(EmulatorTransport())
    elm.initialize()
    assert elm.is_can
    values = elm.read_pids(list(LIVE_PIDS))
    assert values["0C"] and values["0C"] > 500, values
    assert elm.read_vin() == EmulatorTransport.VIN
    stored, _, _ = elm.read_dtc()
    assert stored == ["P2002", "P0401"], stored
    assert describe_dtc("P2002").startswith("Sprawność filtra DPF")
    ready = elm.read_readiness()
    assert ready["mil"] and ready["diesel"]
    assert elm.clear_dtc()
    assert elm.read_dtc()[0] == []
    # odpowiedź wieloramkowa jak z prawdziwego auta
    vin = ELM327._assemble(["014", "0: 49 02 01 5A 41 52", "1: 39 33 39 30 30 30 30",
                            "2: 30 31 32 33 34 35 36"])
    assert bytes(vin[0][3:]).decode() == "ZAR93900000123456"
    print("OK – wszystkie testy przeszly")


if __name__ == "__main__":
    main()
