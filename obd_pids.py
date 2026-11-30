"""Definicje parametrów na żywo (tryb 01) i ich dekodowanie."""


def _a(d):
    return d[0]


def _ab(d):
    return d[0] * 256 + d[1]


# pid -> (nazwa, jednostka, funkcja dekodująca, liczba bajtów, maks. do skali zegara)
LIVE_PIDS = {
    "0C": ("Obroty silnika", "obr/min", lambda d: _ab(d) / 4, 2, 5000),
    "0D": ("Prędkość", "km/h", lambda d: _a(d), 1, 240),
    "05": ("Temp. płynu", "°C", lambda d: _a(d) - 40, 1, 130),
    "0F": ("Temp. powietrza", "°C", lambda d: _a(d) - 40, 1, 80),
    "0B": ("Ciśnienie w kolektorze", "mbar", lambda d: _a(d) * 10, 1, 2550),
    "10": ("Przepływomierz MAF", "g/s", lambda d: _ab(d) / 100, 2, 200),
    "04": ("Obciążenie silnika", "%", lambda d: _a(d) * 100 / 255, 1, 100),
    "11": ("Położenie pedału/przepustnicy", "%", lambda d: _a(d) * 100 / 255, 1, 100),
    "23": ("Ciśnienie paliwa (rail)", "bar", lambda d: _ab(d) * 10 / 100, 2, 1600),
    "2C": ("Zadane otwarcie EGR", "%", lambda d: _a(d) * 100 / 255, 1, 100),
    "42": ("Napięcie sterownika", "V", lambda d: _ab(d) / 1000, 2, 16),
    "5C": ("Temp. oleju", "°C", lambda d: _a(d) - 40, 1, 150),
}

# Parametry pokazywane jako zegary na ekranie "Na żywo"
GAUGE_PIDS = ["0C", "0B", "05", "23"]
# Parametry pokazywane jako kafelki
TILE_PIDS = ["10", "2C", "42", "0F", "0D", "04", "11", "5C"]


def decode_pid(pid, data):
    """Zwraca wartość liczbową dla podanego PID-u albo None."""
    info = LIVE_PIDS.get(pid.upper())
    if info is None or data is None or len(data) < info[3]:
        return None
    return round(info[2](data), 2)


# --- Gotowość systemów (PID 01) ---------------------------------------------

DIESEL_TESTS = {
    0: "Katalizator NMHC",
    1: "Układ NOx / SCR",
    3: "Ciśnienie doładowania",
    5: "Czujniki spalin",
    6: "Filtr cząstek stałych (DPF)",
    7: "Układ EGR / VVT",
}
PETROL_TESTS = {
    0: "Katalizator",
    1: "Podgrzewany katalizator",
    2: "Układ odparowania (EVAP)",
    3: "Wtórne powietrze",
    5: "Sonda lambda",
    6: "Grzałka sondy lambda",
    7: "Układ EGR / VVT",
}
CONTINUOUS_TESTS = {0: "Wypadanie zapłonów", 1: "Układ paliwowy", 2: "Podzespoły"}


def decode_readiness(data):
    """Dekoduje PID 01. Zwraca słownik z MIL, liczbą błędów i listą testów."""
    if data is None or len(data) < 4:
        return None
    a, b, c, d = data[:4]
    diesel = bool(b & 0x08)
    result = {
        "mil": bool(a & 0x80),
        "dtc_count": a & 0x7F,
        "diesel": diesel,
        "tests": [],
    }
    for bit, name in CONTINUOUS_TESTS.items():
        if b & (1 << bit):
            result["tests"].append((name, not (b & (1 << (bit + 4)))))
    table = DIESEL_TESTS if diesel else PETROL_TESTS
    for bit, name in table.items():
        if c & (1 << bit):
            result["tests"].append((name, not (d & (1 << bit))))
    return result
