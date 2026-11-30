"""Dekodowanie kodów błędów (DTC) i opisy po polsku."""

_LETTERS = "PCBU"

DTC_PL = {
    "P0045": "Sterowanie zaworem doładowania turbo – obwód otwarty",
    "P0046": "Sterowanie zaworem doładowania turbo – zakres/działanie",
    "P0087": "Ciśnienie paliwa w szynie za niskie",
    "P0088": "Ciśnienie paliwa w szynie za wysokie",
    "P0093": "Wykryto duży wyciek paliwa",
    "P0100": "Przepływomierz (MAF) – usterka obwodu",
    "P0101": "Przepływomierz (MAF) – zakres/działanie",
    "P0102": "Przepływomierz (MAF) – niskie napięcie",
    "P0103": "Przepływomierz (MAF) – wysokie napięcie",
    "P0110": "Czujnik temperatury powietrza – usterka obwodu",
    "P0115": "Czujnik temperatury płynu – usterka obwodu",
    "P0116": "Czujnik temperatury płynu – zakres/działanie",
    "P0117": "Czujnik temperatury płynu – niskie napięcie",
    "P0118": "Czujnik temperatury płynu – wysokie napięcie",
    "P0180": "Czujnik temperatury paliwa – usterka obwodu",
    "P0190": "Czujnik ciśnienia paliwa w szynie – usterka obwodu",
    "P0191": "Czujnik ciśnienia paliwa w szynie – zakres/działanie",
    "P0201": "Wtryskiwacz cylindra 1 – usterka obwodu",
    "P0202": "Wtryskiwacz cylindra 2 – usterka obwodu",
    "P0203": "Wtryskiwacz cylindra 3 – usterka obwodu",
    "P0204": "Wtryskiwacz cylindra 4 – usterka obwodu",
    "P0205": "Wtryskiwacz cylindra 5 – usterka obwodu",
    "P0234": "Nadmierne doładowanie turbosprężarki",
    "P0235": "Czujnik ciśnienia doładowania – usterka obwodu",
    "P0236": "Czujnik ciśnienia doładowania – zakres/działanie",
    "P0299": "Zbyt niskie doładowanie turbosprężarki",
    "P0335": "Czujnik położenia wału korbowego – usterka obwodu",
    "P0336": "Czujnik położenia wału korbowego – zakres/działanie",
    "P0340": "Czujnik położenia wałka rozrządu – usterka obwodu",
    "P0380": "Świece żarowe – usterka obwodu",
    "P0381": "Kontrolka świec żarowych – usterka obwodu",
    "P0400": "Recyrkulacja spalin (EGR) – usterka przepływu",
    "P0401": "Niewystarczający przepływ EGR",
    "P0402": "Nadmierny przepływ EGR",
    "P0403": "Zawór EGR – usterka obwodu sterowania",
    "P0404": "Zawór EGR – zakres/działanie",
    "P0405": "Czujnik położenia EGR – niskie napięcie",
    "P0406": "Czujnik położenia EGR – wysokie napięcie",
    "P0470": "Czujnik ciśnienia spalin – usterka obwodu",
    "P0471": "Czujnik ciśnienia spalin – zakres/działanie",
    "P0480": "Wentylator chłodnicy 1 – usterka obwodu",
    "P0500": "Czujnik prędkości pojazdu – usterka",
    "P0560": "Napięcie instalacji – usterka",
    "P0562": "Napięcie instalacji za niskie",
    "P0563": "Napięcie instalacji za wysokie",
    "P0601": "Sterownik silnika – błąd pamięci",
    "P0606": "Sterownik silnika – błąd procesora",
    "P0670": "Moduł świec żarowych – usterka obwodu",
    "P0700": "Skrzynia biegów – zgłoszony błąd sterownika",
    "P2002": "Sprawność filtra DPF poniżej progu",
    "P2003": "Sprawność filtra DPF poniżej progu (bank 2)",
    "P2263": "Turbosprężarka – działanie układu doładowania",
    "P242F": "Filtr DPF – nadmierne zapełnienie popiołem",
    "P2452": "Czujnik różnicy ciśnień DPF – usterka obwodu",
    "P2453": "Czujnik różnicy ciśnień DPF – zakres/działanie",
    "P2454": "Czujnik różnicy ciśnień DPF – niskie napięcie",
    "P2455": "Czujnik różnicy ciśnień DPF – wysokie napięcie",
    "P2458": "Filtr DPF – przekroczony czas regeneracji",
    "P2463": "Filtr DPF – nadmierne zapełnienie sadzą",
    "U0001": "Magistrala CAN – usterka komunikacji",
    "U0100": "Brak komunikacji ze sterownikiem silnika",
    "U0121": "Brak komunikacji ze sterownikiem ABS",
    "U0155": "Brak komunikacji z zestawem wskaźników",
}

POSSIBLE_CAUSES = {
    "P2002": "zapchany filtr DPF, uszkodzony czujnik różnicy ciśnień lub jego przewody, "
             "jazda tylko na krótkich trasach bez regeneracji.",
    "P0401": "zakopcony zawór EGR, zapchana chłodnica EGR, nieszczelny dolot, "
             "usterka przepływomierza.",
    "P0299": "nieszczelny dolot lub intercooler, zawór sterujący turbo, "
             "zużyta turbosprężarka, zapchany DPF.",
    "P0087": "zapchany filtr paliwa, słaba pompa wstępna, zawór regulacji ciśnienia, "
             "przecieki z wtryskiwaczy.",
    "P0380": "przepalona świeca żarowa, moduł świec, przewody lub złącze.",
    "P2463": "zbyt dużo sadzy – wykonać regenerację, sprawdzić czujnik różnicy ciśnień "
             "i przyczyny dymienia.",
}


def decode_dtc_bytes(b1, b2):
    """Zamienia 2 bajty na kod typu P0401."""
    letter = _LETTERS[(b1 >> 6) & 0x03]
    return f"{letter}{(b1 >> 4) & 0x03}{b1 & 0x0F:X}{b2:02X}"


def decode_dtc_response(payloads, is_can=True):
    """payloads: lista list bajtów odpowiedzi (każda zaczyna się od 0x43/0x47/0x4A)."""
    codes = []
    for data in payloads:
        if not data:
            continue
        body = data[1:]
        if is_can and body:
            body = body[1:]  # w CAN pierwszy bajt to liczba błędów
        for i in range(0, len(body) - 1, 2):
            b1, b2 = body[i], body[i + 1]
            if b1 == 0 and b2 == 0:
                continue
            code = decode_dtc_bytes(b1, b2)
            if code not in codes:
                codes.append(code)
    return codes


def describe_dtc(code):
    code = code.upper()
    if code in DTC_PL:
        return DTC_PL[code]
    if len(code) == 5 and code[1] in "13":
        return "Kod producenta – brak opisu w bazie"
    return "Brak opisu w bazie"


def possible_causes(code):
    return POSSIBLE_CAUSES.get(code.upper())
