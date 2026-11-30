"""Diagnostica 159 – program diagnostyczny OBD-II (ELM327) dla Alfy Romeo 159 diesel.

Autor: Karol Bierut
Uruchomienie:  python main.py
"""
import csv
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from collections import deque
from datetime import datetime
from tkinter import messagebox, ttk

from obd_dtc import describe_dtc, possible_causes
from obd_elm327 import ELM327, OBDError, SerialTransport, list_serial_ports
from obd_emulator import EmulatorTransport
from obd_pids import GAUGE_PIDS, LIVE_PIDS, TILE_PIDS
from db import Database
from report import build_report

APP_NAME = "Diagnostica 159"
VERSION = "1.0.0"

# --- kolory (styl z makiety) -------------------------------------------------
BG = "#0b0c0e"
PANEL = "#14161a"
PANEL2 = "#1a1c21"
BORDER = "#25282e"
TEXT = "#eceef1"
MUTED = "#9097a0"
RED = "#c8102e"
RED_L = "#e2233f"
GREEN = "#3fd17a"
ORANGE = "#ffae4a"
BLUE = "#7fb2ff"
FONT = "Segoe UI"
MONO = "Consolas"


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "Diagnostica159")
    os.makedirs(path, exist_ok=True)
    return path


CONFIG_PATH = os.path.join(data_dir(), "config.json")
DEFAULT_CONFIG = {
    "diag_name": "Karol Bierut",
    "diag_role": "Diagnosta",
    "port": "",
    "baud": 38400,
    "demo": True,
}


def load_config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def initials(name):
    parts = [p for p in name.split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


# =============================================================================
# Widżety
# =============================================================================
class Card(tk.Frame):
    def __init__(self, master, title=None, **kw):
        super().__init__(master, bg=PANEL, highlightbackground=BORDER,
                         highlightthickness=1, padx=16, pady=12, **kw)
        if title:
            tk.Label(self, text=title.upper(), bg=PANEL, fg=TEXT,
                     font=(FONT, 12, "bold")).pack(anchor="w", pady=(0, 8))


def button(master, text, cmd, primary=False, **kw):
    b = tk.Button(master, text=text, command=cmd, relief="flat", cursor="hand2",
                  bg=RED if primary else "#1c1f24", fg="white" if primary else TEXT,
                  activebackground=RED_L if primary else "#262a30",
                  activeforeground="white", font=(FONT, 10, "bold" if primary else "normal"),
                  padx=14, pady=8, bd=0, highlightthickness=1,
                  highlightbackground=RED if primary else "#3a3e45", **kw)
    return b


class Gauge(tk.Canvas):
    """Okrągły wskaźnik 270° jak w zegarach Alfy."""

    def __init__(self, master, label, unit, vmax, size=160):
        super().__init__(master, width=size, height=size, bg=PANEL, highlightthickness=0)
        self.size, self.vmax, self.unit, self.label = size, vmax, unit, label
        p = 14
        self.box = (p, p, size - p, size - p)
        self.create_arc(*self.box, start=225, extent=-270, style="arc",
                        outline=BORDER, width=11)
        self.arc = self.create_arc(*self.box, start=225, extent=0, style="arc",
                                   outline=RED_L, width=11)
        c = size / 2
        self.val = self.create_text(c, c - 6, text="—", fill=TEXT, font=(FONT, 22, "bold"))
        self.create_text(c, c + 20, text=unit, fill=MUTED, font=(FONT, 9))
        self.create_text(c, size - 12, text=label, fill="#c7cacf", font=(FONT, 10))

    def set(self, value):
        if value is None:
            self.itemconfig(self.val, text="—")
            self.itemconfig(self.arc, extent=0)
            return
        f = max(0.0, min(1.0, value / self.vmax))
        self.itemconfig(self.arc, extent=-270 * f,
                        outline=ORANGE if f > 0.85 else RED_L)
        self.itemconfig(self.val, text=f"{value:.0f}" if abs(value) >= 10 else f"{value:.1f}")


class Tile(tk.Frame):
    def __init__(self, master, label, unit):
        super().__init__(master, bg=PANEL, highlightbackground=BORDER,
                         highlightthickness=1, padx=14, pady=10)
        tk.Label(self, text=label, bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
        row = tk.Frame(self, bg=PANEL)
        row.pack(anchor="w")
        self.val = tk.Label(row, text="—", bg=PANEL, fg=TEXT, font=(FONT, 18, "bold"))
        self.val.pack(side="left")
        tk.Label(row, text=" " + unit, bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(
            side="left", anchor="s", pady=(0, 4))

    def set(self, value):
        self.val.config(text="—" if value is None else
                        (f"{value:.0f}" if abs(value) >= 100 else f"{value:.1f}"))


class Chart(tk.Canvas):
    """Wykres ostatnich wartości (obroty + MAF)."""

    def __init__(self, master, points=120):
        super().__init__(master, height=170, bg=PANEL, highlightthickness=0)
        self.a = deque(maxlen=points)
        self.b = deque(maxlen=points)
        self.points = points
        self.bind("<Configure>", lambda e: self.redraw())

    def push(self, a, b):
        self.a.append(a or 0)
        self.b.append(b or 0)
        self.redraw()

    def _line(self, data, vmax, color, w, h):
        if len(data) < 2:
            return
        step = w / (self.points - 1)
        coords = []
        for i, v in enumerate(data):
            coords += [i * step, h - 8 - (h - 16) * min(1, v / vmax)]
        self.create_line(*coords, fill=color, width=2, smooth=True)

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        for i in range(1, 4):
            self.create_line(0, h * i / 4, w, h * i / 4, fill="#23262b")
        self._line(self.a, 5000, RED_L, w, h)
        self._line(self.b, 200, BLUE, w, h)


# =============================================================================
# Strony
# =============================================================================
class Page(tk.Frame):
    title = ""
    subtitle = ""

    def __init__(self, app):
        super().__init__(app.content, bg=BG)
        self.app = app
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", pady=(0, 14))
        left = tk.Frame(head, bg=BG)
        left.pack(side="left")
        tk.Label(left, text=self.title.upper(), bg=BG, fg=TEXT,
                 font=(FONT, 20, "bold")).pack(anchor="w")
        tk.Label(left, text=self.subtitle, bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        self.actions = tk.Frame(head, bg=BG)
        self.actions.pack(side="right")

    def on_show(self):
        pass

    def on_hide(self):
        pass


class LivePage(Page):
    title = "Parametry na żywo"
    subtitle = "Odczyt w czasie rzeczywistym z interfejsu ELM327"

    def __init__(self, app):
        super().__init__(app)
        self.running = False
        self.log_file = None
        self.log_writer = None
        self.btn_start = button(self.actions, "Start", self.toggle, primary=True)
        self.btn_start.pack(side="right", padx=(8, 0))
        self.btn_log = button(self.actions, "Nagrywaj CSV", self.toggle_log)
        self.btn_log.pack(side="right")

        row = tk.Frame(self, bg=BG)
        row.pack(fill="x")
        self.gauges = {}
        for i, pid in enumerate(GAUGE_PIDS):
            name, unit, _, _, vmax = LIVE_PIDS[pid]
            frame = tk.Frame(row, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
            frame.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 12, 0))
            row.columnconfigure(i, weight=1)
            g = Gauge(frame, name, unit, vmax)
            g.pack(pady=8)
            self.gauges[pid] = g

        mid = tk.Frame(self, bg=BG)
        mid.pack(fill="both", expand=True, pady=12)
        chart_card = Card(mid, "Wykres na żywo")
        chart_card.pack(side="left", fill="both", expand=True)
        legend = tk.Frame(chart_card, bg=PANEL)
        legend.pack(anchor="w")
        tk.Label(legend, text="━ obroty", bg=PANEL, fg=RED_L, font=(FONT, 9)).pack(side="left")
        tk.Label(legend, text="   ━ MAF", bg=PANEL, fg=BLUE, font=(FONT, 9)).pack(side="left")
        self.chart = Chart(chart_card)
        self.chart.pack(fill="both", expand=True, pady=(6, 0))

        tiles = tk.Frame(mid, bg=BG)
        tiles.pack(side="left", fill="y", padx=(12, 0))
        self.tiles = {}
        for i, pid in enumerate(TILE_PIDS):
            name, unit = LIVE_PIDS[pid][:2]
            t = Tile(tiles, name, unit)
            t.grid(row=i // 2, column=i % 2, sticky="nsew", padx=(0, 8), pady=(0, 8))
            self.tiles[pid] = t
        tiles.columnconfigure(0, weight=1, minsize=150)
        tiles.columnconfigure(1, weight=1, minsize=150)

        self.status = tk.Label(self, text="Połącz się z samochodem, aby zobaczyć dane.",
                               bg=BG, fg=MUTED, font=(FONT, 9))
        self.status.pack(anchor="w")

    def toggle(self):
        if not self.app.elm:
            messagebox.showinfo(APP_NAME, "Najpierw połącz się z interfejsem (przycisk w nagłówku).")
            return
        self.running = not self.running
        self.btn_start.config(text="Stop" if self.running else "Start")
        if self.running:
            self.poll()

    def toggle_log(self):
        if self.log_file:
            self.log_file.close()
            self.log_file = self.log_writer = None
            self.btn_log.config(text="Nagrywaj CSV")
            return
        os.makedirs(os.path.join(data_dir(), "logi"), exist_ok=True)
        path = os.path.join(data_dir(), "logi",
                            datetime.now().strftime("log_%Y-%m-%d_%H-%M-%S.csv"))
        self.log_file = open(path, "w", newline="", encoding="utf-8-sig")
        self.log_writer = csv.writer(self.log_file, delimiter=";")
        pids = GAUGE_PIDS + TILE_PIDS
        self.log_writer.writerow(["czas"] + [f"{LIVE_PIDS[p][0]} [{LIVE_PIDS[p][1]}]" for p in pids])
        self.btn_log.config(text="Zatrzymaj zapis")
        self.status.config(text=f"Zapis do pliku: {path}")

    def poll(self):
        if not self.running or not self.app.elm:
            return
        pids = GAUGE_PIDS + TILE_PIDS
        t0 = time.time()

        def done(values):
            self.app.last_live = values
            for pid, g in self.gauges.items():
                g.set(values.get(pid))
            for pid, t in self.tiles.items():
                t.set(values.get(pid))
            self.chart.push(values.get("0C"), values.get("10"))
            if self.log_writer:
                self.log_writer.writerow([datetime.now().strftime("%H:%M:%S.%f")[:-3]] +
                                         [values.get(p, "") for p in pids])
            self.status.config(text=f"Odświeżanie: {int((time.time() - t0) * 1000)} ms")
            self.after(150, self.poll)

        self.app.run_bg(lambda: self.app.elm.read_pids(pids), done, self.on_error)

    def on_error(self, exc):
        self.running = False
        self.btn_start.config(text="Start")
        self.app.show_error(exc)

    def on_hide(self):
        pass


class DtcPage(Page):
    title = "Błędy i gotowość"
    subtitle = "Odczyt i kasowanie kodów błędów, zamrożona ramka, testy gotowości"

    def __init__(self, app):
        super().__init__(app)
        button(self.actions, "Kasuj błędy", self.clear, primary=True).pack(side="right", padx=(8, 0))
        button(self.actions, "Skanuj", self.scan).pack(side="right")
        self.codes = []

        top = tk.Frame(self, bg=BG)
        top.pack(fill="both", expand=True)
        card = Card(top, "Kody błędów")
        card.pack(side="left", fill="both", expand=True)
        self.tree = ttk.Treeview(card, columns=("kod", "opis", "status"), show="headings", height=8)
        for col, w, txt in (("kod", 90, "Kod"), ("opis", 420, "Opis"), ("status", 110, "Status")):
            self.tree.heading(col, text=txt)
            self.tree.column(col, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.cause = tk.Label(card, text="Wybierz błąd, aby zobaczyć możliwe przyczyny.",
                              bg=PANEL2, fg="#c7cacf", font=(FONT, 10), justify="left",
                              wraplength=600, anchor="w", padx=12, pady=10)
        self.cause.pack(fill="x", pady=(10, 0))

        ready = Card(top, "Gotowość (readiness)")
        ready.pack(side="left", fill="y", padx=(12, 0))
        self.mil = tk.Label(ready, text="Kontrolka MIL: —", bg=PANEL, fg=TEXT, font=(FONT, 10, "bold"))
        self.mil.pack(anchor="w", pady=(0, 6))
        self.ready_box = tk.Frame(ready, bg=PANEL)
        self.ready_box.pack(fill="both")

        ff = Card(self, "Zamrożona ramka")
        ff.pack(fill="x", pady=(12, 0))
        self.ff_box = tk.Frame(ff, bg=PANEL)
        self.ff_box.pack(fill="x")
        tk.Label(self.ff_box, text="Brak danych – wykonaj skan.", bg=PANEL, fg=MUTED).pack(anchor="w")

    def scan(self):
        if not self.app.require_connection():
            return
        elm = self.app.elm

        def job():
            stored, pending, permanent = elm.read_dtc()
            readiness = elm.read_readiness()
            ff = elm.read_freeze_frame(["0C", "0D", "05", "04", "0B", "23"])
            return stored, pending, permanent, readiness, ff

        self.app.run_bg(job, self.show, self.app.show_error)

    def show(self, result):
        stored, pending, permanent, readiness, ff = result
        self.tree.delete(*self.tree.get_children())
        self.codes = []
        for codes, status in ((stored, "zapisany"), (pending, "oczekujący"), (permanent, "stały")):
            for c in codes:
                self.codes.append((c, status))
                self.tree.insert("", "end", values=(c, describe_dtc(c), status))
        if not self.codes:
            self.tree.insert("", "end", values=("—", "Brak błędów", ""))
        self.app.last_dtcs = self.codes
        self.app.last_readiness = readiness
        self.app.set_dtc_badge(len(self.codes))

        for w in self.ready_box.winfo_children():
            w.destroy()
        if readiness:
            self.mil.config(text=f"Kontrolka MIL: {'ŚWIECI' if readiness['mil'] else 'zgaszona'}"
                                 f"  ·  błędów: {readiness['dtc_count']}",
                            fg=ORANGE if readiness["mil"] else GREEN)
            for name, ok in readiness["tests"]:
                row = tk.Frame(self.ready_box, bg=PANEL)
                row.pack(fill="x", pady=2)
                tk.Label(row, text=name, bg=PANEL, fg=TEXT, font=(FONT, 10)).pack(side="left")
                tk.Label(row, text="gotowy" if ok else "niegotowy", bg=PANEL,
                         fg=GREEN if ok else ORANGE, font=(FONT, 10)).pack(side="right", padx=(20, 0))

        for w in self.ff_box.winfo_children():
            w.destroy()
        items = [("Błąd", ff.get("dtc") or "—")]
        for pid in ("0C", "0D", "05", "04", "0B", "23"):
            if ff.get(pid) is not None:
                items.append((LIVE_PIDS[pid][0], f"{ff[pid]} {LIVE_PIDS[pid][1]}"))
        for i, (k, v) in enumerate(items):
            cell = tk.Frame(self.ff_box, bg=PANEL)
            cell.grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 40), pady=4)
            tk.Label(cell, text=k.upper(), bg=PANEL, fg=MUTED, font=(FONT, 8)).pack(anchor="w")
            tk.Label(cell, text=v, bg=PANEL, fg=TEXT, font=(FONT, 11, "bold")).pack(anchor="w")

    def on_select(self, _):
        sel = self.tree.selection()
        if not sel:
            return
        code = self.tree.item(sel[0], "values")[0]
        causes = possible_causes(code)
        self.cause.config(text=f"{code} – możliwe przyczyny: {causes}" if causes else
                          f"{code}: {describe_dtc(code)}")

    def clear(self):
        if not self.app.require_connection():
            return
        if not messagebox.askyesno(APP_NAME, "Skasować wszystkie błędy i dane gotowości?\n\n"
                                   "Zapłon włączony, silnik wyłączony."):
            return
        self.app.run_bg(self.app.elm.clear_dtc,
                        lambda ok: (messagebox.showinfo(APP_NAME, "Błędy skasowane." if ok else
                                                        "Sterownik nie potwierdził kasowania."),
                                    self.scan()),
                        self.app.show_error)


class ServicePage(Page):
    title = "Funkcje serwisowe"
    subtitle = "DPF, EGR, wtrysk i testy – Alfa 159 1.9 / 2.4 JTDm"

    MANUFACTURER = {
        "DPF": ["Wymuszona regeneracja DPF", "Reset po wymianie DPF",
                "Kalibracja czujnika różnicy ciśnień", "Odczyt zapełnienia sadzą"],
        "EGR i dolot": ["Reset adaptacji EGR", "Test zaworu EGR", "Test klap wirowych",
                        "Adaptacja przepustnicy"],
        "Wtrysk": ["Kodowanie wtryskiwaczy (IMA)", "Korekty wtryskiwaczy",
                   "Test wyważenia cylindrów"],
        "Testy i obsługa": ["Test świec żarowych", "Test wentylatora", "Reset inspekcji olejowej"],
    }

    def __init__(self, app):
        super().__init__(app)
        grid = tk.Frame(self, bg=BG)
        grid.pack(fill="both", expand=True)

        check = Card(grid, "Kontrola warunków")
        check.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 12))
        tk.Label(check, text="Sprawdza, czy samochód jest gotowy\ndo regeneracji DPF i testów.",
                 bg=PANEL, fg=MUTED, justify="left", font=(FONT, 9)).pack(anchor="w", pady=(0, 8))
        button(check, "Sprawdź warunki", self.check_conditions, primary=True).pack(fill="x", pady=3)
        button(check, "Napięcie akumulatora", self.check_battery).pack(fill="x", pady=3)
        button(check, "Informacje o sterowniku", self.ecu_info).pack(fill="x", pady=3)

        col = 1
        for name, items in self.MANUFACTURER.items():
            card = Card(grid, name)
            card.grid(row=(col // 3), column=col % 3, sticky="nsew",
                      padx=(0, 12 if col % 3 < 2 else 0), pady=(0, 12))
            for it in items:
                button(card, it + "  ›", lambda n=it: self.manufacturer(n)).pack(fill="x", pady=3)
            col += 1
        for c in range(3):
            grid.columnconfigure(c, weight=1)

        logc = Card(self, "Dziennik operacji")
        logc.pack(fill="both", expand=True)
        self.log = tk.Text(logc, height=7, bg="#101215", fg=TEXT, font=(MONO, 10),
                           relief="flat", insertbackground=TEXT)
        self.log.pack(fill="both", expand=True)

    def write(self, msg):
        self.log.insert("end", f"{datetime.now():%H:%M:%S}  {msg}\n")
        self.log.see("end")

    def check_conditions(self):
        if not self.app.require_connection():
            return
        elm = self.app.elm
        self.write("Sprawdzanie warunków…")

        def job():
            v = elm.read_pids(["05", "0C", "0D"])
            v["bat"] = elm.battery_voltage()
            return v

        def done(v):
            ok = True
            for label, val, cond, need in (
                ("Temp. płynu", v.get("05"), lambda x: x >= 70, "≥ 70 °C"),
                ("Obroty", v.get("0C"), lambda x: 600 <= x <= 1000, "bieg jałowy"),
                ("Prędkość", v.get("0D"), lambda x: x == 0, "postój"),
                ("Akumulator", v.get("bat"), lambda x: x >= 12.5, "≥ 12.5 V"),
            ):
                good = val is not None and cond(val)
                ok &= good
                self.write(f"  {'OK ' if good else 'NIE'}  {label}: {val if val is not None else '—'}"
                           f"  (wymagane {need})")
            self.write("Warunki spełnione." if ok else "Warunki NIE są spełnione.")

        self.app.run_bg(job, done, self.app.show_error)

    def check_battery(self):
        if not self.app.require_connection():
            return
        self.app.run_bg(self.app.elm.battery_voltage,
                        lambda v: self.write(f"Napięcie akumulatora: {v} V"), self.app.show_error)

    def ecu_info(self):
        if not self.app.require_connection():
            return
        elm = self.app.elm
        self.app.run_bg(lambda: (elm.read_ecu_name(), elm.read_vin()),
                        lambda r: self.write(f"Sterownik: {r[0] or '—'} · VIN: {r[1] or '—'} · "
                                             f"{elm.protocol_name()} · {elm.version}"),
                        self.app.show_error)

    def manufacturer(self, name):
        self.write(f"{name}: funkcja wymaga protokołu producenta (KWP2000/UDS dla EDC16).")
        messagebox.showinfo(
            APP_NAME,
            f"„{name}”\n\nTa funkcja działa przez protokół producenta sterownika "
            "(Bosch EDC16, KWP2000/UDS), a nie przez standardowe OBD-II.\n\n"
            "Wymaga dobrego interfejsu (np. OBDLink lub kabel KKL) i jest "
            "zaplanowana w kolejnej wersji programu.")


class CustomersPage(Page):
    title = "Klienci i raporty"
    subtitle = "Baza klientów, historia wizyt i raport dla klienta"

    LABELS = (("name", "Imię i nazwisko"), ("phone", "Telefon"), ("email", "E-mail"),
              ("plate", "Nr rejestracyjny"), ("vin", "VIN"), ("car", "Samochód"),
              ("mileage", "Przebieg (km)"))

    def __init__(self, app):
        super().__init__(app)
        self.cid = None
        button(self.actions, "Raport", self.report, primary=True).pack(side="right", padx=(8, 0))
        button(self.actions, "+ Nowy klient", self.new).pack(side="right")

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        left = Card(body, "Klienci")
        left.pack(side="left", fill="y")
        self.q = tk.StringVar()
        self.q.trace_add("write", lambda *_: self.refresh())
        tk.Entry(left, textvariable=self.q, bg="#101215", fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=(FONT, 10), width=30).pack(fill="x", ipady=6, pady=(0, 8))
        self.list = ttk.Treeview(left, columns=("n", "c"), show="headings", height=16)
        self.list.heading("n", text="Klient")
        self.list.heading("c", text="Samochód / VIN")
        self.list.column("n", width=150)
        self.list.column("c", width=150)
        self.list.pack(fill="y", expand=True)
        self.list.bind("<<TreeviewSelect>>", self.on_pick)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        form = Card(right, "Karta klienta")
        form.pack(fill="x")
        grid = tk.Frame(form, bg=PANEL)
        grid.pack(fill="x")
        self.vars = {}
        for i, (key, label) in enumerate(self.LABELS):
            cell = tk.Frame(grid, bg=PANEL)
            cell.grid(row=i // 3, column=i % 3, sticky="ew", padx=(0, 10), pady=4)
            grid.columnconfigure(i % 3, weight=1)
            tk.Label(cell, text=label, bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
            v = tk.StringVar()
            tk.Entry(cell, textvariable=v, bg="#101215", fg=TEXT, insertbackground=TEXT,
                     relief="flat", font=(FONT, 10)).pack(fill="x", ipady=5)
            self.vars[key] = v
        tk.Label(form, text="Uwagi", bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=(6, 0))
        self.notes = tk.Text(form, height=3, bg="#101215", fg=TEXT, insertbackground=TEXT,
                             relief="flat", font=(FONT, 10))
        self.notes.pack(fill="x")
        btns = tk.Frame(form, bg=PANEL)
        btns.pack(fill="x", pady=(10, 0))
        button(btns, "Zapisz", self.save, primary=True).pack(side="left")
        button(btns, "Pobierz VIN z auta", self.fetch_vin).pack(side="left", padx=8)
        button(btns, "Dodaj wizytę", self.add_visit).pack(side="left")
        button(btns, "Usuń", self.delete).pack(side="right")

        hist = Card(right, "Historia wizyt")
        hist.pack(fill="both", expand=True, pady=(12, 0))
        self.visits = ttk.Treeview(hist, columns=("d", "w", "c"), show="headings", height=6)
        for col, w, txt in (("d", 130, "Data"), ("w", 360, "Wykonane prace"), ("c", 160, "Kody")):
            self.visits.heading(col, text=txt)
            self.visits.column(col, width=w)
        self.visits.pack(fill="both", expand=True)
        self.refresh()

    def on_show(self):
        self.refresh()

    def refresh(self):
        self.list.delete(*self.list.get_children())
        for r in self.app.db.search(self.q.get()):
            self.list.insert("", "end", iid=str(r["id"]),
                             values=(r["name"], r["car"] or r["vin"] or ""))

    def form_data(self):
        d = {k: v.get().strip() for k, v in self.vars.items()}
        d["notes"] = self.notes.get("1.0", "end").strip()
        return d

    def new(self):
        self.cid = None
        for v in self.vars.values():
            v.set("")
        self.notes.delete("1.0", "end")
        self.visits.delete(*self.visits.get_children())
        if self.app.vehicle.get("vin"):
            self.vars["vin"].set(self.app.vehicle["vin"])

    def on_pick(self, _):
        sel = self.list.selection()
        if not sel:
            return
        r = self.app.db.get(int(sel[0]))
        self.cid = r["id"]
        for k, v in self.vars.items():
            v.set(r[k] or "")
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", r["notes"] or "")
        self.load_visits()

    def load_visits(self):
        self.visits.delete(*self.visits.get_children())
        if self.cid:
            for v in self.app.db.visits(self.cid):
                self.visits.insert("", "end", values=(v["date"], v["work"], v["codes"]))

    def save(self):
        d = self.form_data()
        if not d["name"]:
            messagebox.showwarning(APP_NAME, "Wpisz imię i nazwisko klienta.")
            return
        self.cid = self.app.db.save_customer(d, self.cid)
        self.refresh()
        self.list.selection_set(str(self.cid))

    def delete(self):
        if self.cid and messagebox.askyesno(APP_NAME, "Usunąć klienta i jego historię?"):
            self.app.db.delete_customer(self.cid)
            self.new()
            self.refresh()

    def fetch_vin(self):
        if not self.app.require_connection():
            return

        def done(vin):
            if vin:
                self.vars["vin"].set(vin)
                self.app.vehicle["vin"] = vin
            else:
                messagebox.showinfo(APP_NAME, "Sterownik nie podał numeru VIN.")

        self.app.run_bg(self.app.elm.read_vin, done, self.app.show_error)

    def add_visit(self):
        if not self.cid:
            self.save()
            if not self.cid:
                return
        win = tk.Toplevel(self)
        win.title("Nowa wizyta")
        win.configure(bg=PANEL, padx=16, pady=16)
        tk.Label(win, text="Wykonane prace", bg=PANEL, fg=TEXT).pack(anchor="w")
        work = tk.Entry(win, width=50, bg="#101215", fg=TEXT, insertbackground=TEXT, relief="flat")
        work.pack(fill="x", ipady=5)
        work.insert(0, "Diagnostyka komputerowa")
        codes = ", ".join(c for c, _ in self.app.last_dtcs)
        tk.Label(win, text=f"Kody z ostatniego skanu: {codes or 'brak'}", bg=PANEL,
                 fg=MUTED).pack(anchor="w", pady=8)

        def ok():
            self.app.db.add_visit(self.cid, work.get(), codes)
            self.load_visits()
            win.destroy()

        button(win, "Zapisz wizytę", ok, primary=True).pack(anchor="e")

    def report(self):
        d = self.form_data()
        if not d["name"]:
            messagebox.showwarning(APP_NAME, "Wybierz lub wpisz klienta.")
            return
        folder = os.path.join(data_dir(), "raporty")
        os.makedirs(folder, exist_ok=True)
        safe = "".join(ch for ch in d["name"] if ch.isalnum() or ch in " -_").strip().replace(" ", "_")
        path = os.path.join(folder, f"raport_{safe}_{datetime.now():%Y-%m-%d_%H-%M}.html")
        build_report(path, self.app.cfg["diag_name"], d, self.app.vehicle,
                     self.app.last_dtcs, self.app.last_readiness, self.app.last_live, d["notes"])
        webbrowser.open("file:///" + path.replace("\\", "/"))


class SettingsPage(Page):
    title = "Ustawienia"
    subtitle = "Połączenie z interfejsem i dane diagnosty"

    def __init__(self, app):
        super().__init__(app)
        card = Card(self, "Połączenie")
        card.pack(fill="x")
        self.demo = tk.BooleanVar(value=app.cfg["demo"])
        tk.Checkbutton(card, text="Tryb demo (bez samochodu)", variable=self.demo, bg=PANEL,
                       fg=TEXT, selectcolor="#101215", activebackground=PANEL,
                       activeforeground=TEXT, font=(FONT, 10)).pack(anchor="w")
        row = tk.Frame(card, bg=PANEL)
        row.pack(fill="x", pady=8)
        tk.Label(row, text="Port:", bg=PANEL, fg=MUTED).pack(side="left")
        self.port = ttk.Combobox(row, width=14, values=list_serial_ports())
        self.port.set(app.cfg["port"])
        self.port.pack(side="left", padx=6)
        button(row, "Odśwież", lambda: self.port.config(values=list_serial_ports())).pack(side="left")
        tk.Label(row, text="   Prędkość:", bg=PANEL, fg=MUTED).pack(side="left")
        self.baud = ttk.Combobox(row, width=8, values=[9600, 38400, 115200, 230400, 500000])
        self.baud.set(app.cfg["baud"])
        self.baud.pack(side="left", padx=6)

        who = Card(self, "Diagnosta")
        who.pack(fill="x", pady=12)
        self.name = tk.StringVar(value=app.cfg["diag_name"])
        self.role = tk.StringVar(value=app.cfg["diag_role"])
        for label, var in (("Imię i nazwisko", self.name), ("Funkcja", self.role)):
            tk.Label(who, text=label, bg=PANEL, fg=MUTED, font=(FONT, 9)).pack(anchor="w")
            tk.Entry(who, textvariable=var, bg="#101215", fg=TEXT, insertbackground=TEXT,
                     relief="flat", font=(FONT, 10), width=40).pack(anchor="w", ipady=5, pady=(0, 6))
        button(self, "Zapisz ustawienia", self.save, primary=True).pack(anchor="w")
        tk.Label(self, text=f"{APP_NAME} {VERSION} · dane programu: {data_dir()}",
                 bg=BG, fg=MUTED, font=(FONT, 9)).pack(anchor="w", pady=12)

    def save(self):
        cfg = self.app.cfg
        cfg["demo"] = self.demo.get()
        cfg["port"] = self.port.get().strip()
        try:
            cfg["baud"] = int(self.baud.get())
        except ValueError:
            cfg["baud"] = 38400
        cfg["diag_name"] = self.name.get().strip() or "Diagnosta"
        cfg["diag_role"] = self.role.get().strip()
        save_config(cfg)
        self.app.update_header()
        messagebox.showinfo(APP_NAME, "Zapisano ustawienia.")


# =============================================================================
# Aplikacja
# =============================================================================
class App(tk.Tk):
    NAV = (("live", "Na żywo", LivePage), ("dtc", "Błędy DTC", DtcPage),
           ("service", "DPF / EGR / serwis", ServicePage),
           ("customers", "Klienci i raporty", CustomersPage),
           ("settings", "Ustawienia", SettingsPage))

    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.db = Database(os.path.join(data_dir(), "klienci.db"))
        self.elm = None
        self.vehicle = {}
        self.last_dtcs = []
        self.last_readiness = None
        self.last_live = {}
        self.jobs = queue.Queue()
        self.results = queue.Queue()
        threading.Thread(target=self._worker, daemon=True).start()

        self.title(f"{APP_NAME} – diagnostyka OBD")
        self.geometry("1280x820")
        self.minsize(1100, 720)
        self.configure(bg=BG)
        self._style()
        self._header()

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)
        nav = tk.Frame(body, bg="#0e0f12", width=220, padx=12, pady=18)
        nav.pack(side="left", fill="y")
        nav.pack_propagate(False)
        self.content = tk.Frame(body, bg=BG, padx=26, pady=20)
        self.content.pack(side="left", fill="both", expand=True)

        self.pages, self.nav_buttons = {}, {}
        for key, label, cls in self.NAV:
            b = tk.Button(nav, text="  " + label, anchor="w", relief="flat", bd=0, cursor="hand2",
                          font=(FONT, 11), padx=12, pady=10, bg="#0e0f12", fg="#c7cacf",
                          activebackground=RED, activeforeground="white",
                          command=lambda k=key: self.show(k))
            b.pack(fill="x", pady=2)
            self.nav_buttons[key] = b
            self.pages[key] = cls(self)
        self.dtc_badge = tk.Label(self.nav_buttons["dtc"], text="", bg="#3a1218", fg="#ff8a98",
                                  font=(FONT, 9))
        tk.Label(nav, text=f"v{VERSION}", bg="#0e0f12", fg="#555a62").pack(side="bottom", anchor="w")
        self.current = None
        self.show("live")
        self.after(50, self._poll_results)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # --- wygląd ------------------------------------------------------------
    def _style(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("Treeview", background="#101215", fieldbackground="#101215",
                    foreground=TEXT, rowheight=28, bordercolor=BORDER, font=(FONT, 10))
        s.configure("Treeview.Heading", background=PANEL2, foreground=MUTED,
                    relief="flat", font=(FONT, 9, "bold"))
        s.map("Treeview", background=[("selected", "#3a0f17")], foreground=[("selected", "white")])
        s.configure("TCombobox", fieldbackground="#101215", background=PANEL2, foreground=TEXT)

    def _header(self):
        h = tk.Frame(self, bg="#15171b", padx=24, pady=12)
        h.pack(fill="x")
        logo = tk.Canvas(h, width=54, height=54, bg="#15171b", highlightthickness=0)
        logo.pack(side="left")
        logo.create_oval(2, 2, 52, 52, fill="#b8bcc2", outline="")
        logo.create_oval(6, 6, 48, 48, fill="#121418", outline="")
        logo.create_oval(10, 10, 44, 44, outline=RED, width=2)
        logo.create_line(19, 36, 27, 17, 35, 36, fill=TEXT, width=3, capstyle="round",
                         joinstyle="round")
        logo.create_line(22.5, 29, 31.5, 29, fill=TEXT, width=3, capstyle="round")
        t = tk.Frame(h, bg="#15171b", padx=12)
        t.pack(side="left")
        row = tk.Frame(t, bg="#15171b")
        row.pack(anchor="w")
        tk.Label(row, text="DIAGNOSTICA ", bg="#15171b", fg=TEXT, font=(FONT, 18, "bold")).pack(side="left")
        tk.Label(row, text="159", bg="#15171b", fg=RED_L, font=(FONT, 18, "bold")).pack(side="left")
        self.subtitle = tk.Label(t, text="Alfa 159 diesel · OBD-II / ELM327", bg="#15171b",
                                 fg=MUTED, font=(FONT, 9))
        self.subtitle.pack(anchor="w")

        right = tk.Frame(h, bg="#15171b")
        right.pack(side="right")
        self.avatar = tk.Canvas(right, width=44, height=44, bg="#15171b", highlightthickness=0)
        self.avatar.pack(side="right")
        who = tk.Frame(right, bg="#15171b", padx=10)
        who.pack(side="right")
        self.name_lbl = tk.Label(who, bg="#15171b", fg=TEXT, font=(FONT, 11, "bold"))
        self.name_lbl.pack(anchor="e")
        self.role_lbl = tk.Label(who, bg="#15171b", fg=MUTED, font=(FONT, 9))
        self.role_lbl.pack(anchor="e")
        self.conn_btn = button(right, "Połącz", self.toggle_connection, primary=True)
        self.conn_btn.pack(side="right", padx=16)
        self.status = tk.Label(right, text="● rozłączono", bg="#15171b", fg=MUTED, font=(FONT, 10))
        self.status.pack(side="right")
        tk.Frame(self, bg=RED, height=2).pack(fill="x")
        self.update_header()

    def update_header(self):
        self.name_lbl.config(text=self.cfg["diag_name"])
        self.role_lbl.config(text=self.cfg["diag_role"])
        self.avatar.delete("all")
        self.avatar.create_oval(2, 2, 42, 42, fill=RED, outline="")
        self.avatar.create_text(22, 22, text=initials(self.cfg["diag_name"]), fill="white",
                                font=(FONT, 12, "bold"))

    def set_dtc_badge(self, n):
        if n:
            self.dtc_badge.config(text=f" {n} ")
            self.dtc_badge.place(relx=1.0, rely=0.5, anchor="e", x=-10)
        else:
            self.dtc_badge.place_forget()

    def show(self, key):
        if self.current:
            self.pages[self.current].pack_forget()
            self.pages[self.current].on_hide()
            self.nav_buttons[self.current].config(bg="#0e0f12", fg="#c7cacf", font=(FONT, 11))
        self.current = key
        self.pages[key].pack(fill="both", expand=True)
        self.pages[key].on_show()
        self.nav_buttons[key].config(bg=RED, fg="white", font=(FONT, 11, "bold"))

    # --- praca w tle (komunikacja nie blokuje okna) -----------------------
    def _worker(self):
        while True:
            fn, ok, err = self.jobs.get()
            try:
                self.results.put((ok, fn()))
            except Exception as exc:  # noqa: BLE001
                self.results.put((err, exc))

    def run_bg(self, fn, ok, err):
        self.jobs.put((fn, ok, err))

    def _poll_results(self):
        try:
            while True:
                cb, value = self.results.get_nowait()
                if cb:
                    cb(value)
        except queue.Empty:
            pass
        self.after(30, self._poll_results)

    def show_error(self, exc):
        messagebox.showerror(APP_NAME, str(exc))
        if isinstance(exc, OBDError) and "timeout" in str(exc).lower():
            self.disconnect()

    # --- połączenie ---------------------------------------------------------
    def require_connection(self):
        if self.elm:
            return True
        messagebox.showinfo(APP_NAME, "Najpierw połącz się z interfejsem (przycisk „Połącz”).")
        return False

    def toggle_connection(self):
        if self.elm:
            self.disconnect()
            return
        demo, port, baud = self.cfg["demo"], self.cfg["port"], self.cfg["baud"]
        if not demo and not port:
            messagebox.showinfo(APP_NAME, "Wybierz port COM w Ustawieniach albo włącz tryb demo.")
            self.show("settings")
            return
        self.status.config(text="● łączenie…", fg=ORANGE)
        self.conn_btn.config(state="disabled")

        def job():
            transport = EmulatorTransport() if demo else SerialTransport(port, baud)
            elm = ELM327(transport)
            try:
                elm.initialize()
                vin = elm.read_vin()
                ecu = elm.read_ecu_name()
            except Exception:
                elm.close()
                raise
            return elm, vin, ecu

        def done(res):
            self.elm, vin, ecu = res
            self.vehicle = {"vin": vin, "ecu": ecu, "protocol": self.elm.protocol_name()}
            where = "DEMO" if demo else port
            self.status.config(text=f"● {where} · połączono", fg=GREEN)
            self.conn_btn.config(state="normal", text="Rozłącz")
            self.subtitle.config(text=f"VIN {vin or '—'} · {ecu or 'sterownik silnika'} · "
                                      f"{self.elm.protocol_name()}")
            if vin:
                known = self.db.find_by_vin(vin)
                if known:
                    self.subtitle.config(text=self.subtitle.cget("text") + f" · klient: {known['name']}")

        def fail(exc):
            self.status.config(text="● błąd połączenia", fg=RED_L)
            self.conn_btn.config(state="normal", text="Połącz")
            messagebox.showerror(APP_NAME, str(exc))

        self.run_bg(job, done, fail)

    def disconnect(self):
        live = self.pages["live"]
        live.running = False
        live.btn_start.config(text="Start")
        if self.elm:
            elm, self.elm = self.elm, None
            self.run_bg(elm.close, None, None)
        self.status.config(text="● rozłączono", fg=MUTED)
        self.conn_btn.config(text="Połącz", state="normal")
        self.subtitle.config(text="Alfa 159 diesel · OBD-II / ELM327")

    def on_close(self):
        live = self.pages["live"]
        if live.log_file:
            live.log_file.close()
        if self.elm:
            self.elm.close()
        self.destroy()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
