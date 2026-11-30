# Diagnostica 159

Program diagnostyczny OBD-II dla **Alfy Romeo 159 diesel** (1.9 / 2.4 JTDm), działający z interfejsem **ELM327** (USB lub Bluetooth).
Autor: **Karol Bierut**

![Projekt wyglądu](podglad.png)

## Funkcje

**Na żywo**
- zegary: obroty, ciśnienie w kolektorze (doładowanie), temperatura płynu, ciśnienie paliwa w szynie
- kafelki: MAF, zadane otwarcie EGR, napięcie, temperatura powietrza, prędkość, obciążenie, pedał, temperatura oleju
- wykres na żywo (obroty + MAF)
- nagrywanie przejazdu do pliku CSV (otwiera się w Excelu)

**Błędy DTC**
- odczyt błędów zapisanych, oczekujących i stałych
- opisy błędów po polsku i możliwe przyczyny (DPF, EGR, doładowanie, wtrysk, świece)
- kasowanie błędów
- zamrożona ramka (parametry z chwili wystąpienia błędu)
- gotowość systemów (readiness) i stan kontrolki MIL

**Serwis**
- kontrola warunków przed regeneracją DPF (temperatura, obroty, postój, akumulator)
- napięcie akumulatora, informacje o sterowniku, VIN, protokół
- lista funkcji producenta (regeneracja DPF, reset adaptacji EGR, kodowanie wtryskiwaczy itd.) – **przygotowane w interfejsie, działanie w kolejnej wersji** (wymagają protokołu KWP2000/UDS sterownika Bosch EDC16, a nie zwykłego OBD-II)

**Klienci i raporty**
- baza klientów (imię i nazwisko, telefon, e-mail, rejestracja, VIN, przebieg, uwagi)
- pobieranie VIN prosto z auta, rozpoznawanie znanego klienta po VIN
- historia wizyt z kodami błędów
- raport dla klienta z podpisem diagnosty – otwiera się w przeglądarce, „Drukuj → Zapisz jako PDF”

**Tryb demo** – program działa bez samochodu (emulator ELM327), dobry do pokazania i testów.

## Uruchomienie

### Gotowy plik .exe (Windows, 32-bit)
W zakładce **Actions** na GitHubie po każdej zmianie budowany jest plik `Diagnostica159.exe` (32-bit, działa też na 64-bit Windows).
Wejdź w ostatnie uruchomienie → **Artifacts** → pobierz `Diagnostica159-win32`.
Po dodaniu tagu wersji (np. `v1.0.0`) plik trafia też do zakładki **Releases**.

### Z kodu (Python 3.9+)
```
pip install -r requirements.txt
python main.py
```

## Podłączenie
1. Podłącz ELM327 do gniazda OBD (pod kierownicą) i do komputera.
2. Włącz zapłon.
3. W programie: **Ustawienia** → odznacz *Tryb demo*, wybierz port COM (np. `COM3`), prędkość zwykle `38400` → **Zapisz**.
4. Kliknij **Połącz** w nagłówku.

Dane programu (baza klientów, raporty, logi CSV, ustawienia) zapisują się w `%APPDATA%\Diagnostica159`.

## Struktura
```
main.py            okno programu (Tkinter)
obd_elm327.py      komunikacja z ELM327
obd_pids.py        parametry na żywo i gotowość
obd_dtc.py         kody błędów i opisy po polsku
obd_emulator.py    tryb demo
db.py              baza klientów (SQLite)
report.py          raport dla klienta
test_demo.py       test w trybie demo
```

## Uwaga
Program obsługuje funkcje serwisowe (regeneracja, adaptacje, kalibracje). Nie zawiera i nie będzie zawierał wyłączania (usuwania) DPF ani EGR – to niezgodne z prawem usuwanie układów oczyszczania spalin.

## Licencja
MIT
