"""Raport diagnostyczny dla klienta (HTML – do druku lub zapisu jako PDF)."""
import html
from datetime import datetime

from obd_dtc import describe_dtc
from obd_pids import LIVE_PIDS


def _e(v):
    return html.escape(str(v if v not in (None, "") else "—"))


def build_report(path, diag_name, customer, vehicle, dtcs, readiness, live, notes=""):
    """customer/vehicle: słowniki; dtcs: lista (kod, status); live: {pid: wartość}."""
    now = datetime.now().strftime("%d.%m.%Y %H:%M")
    rows_dtc = "".join(
        f"<tr><td class='mono'>{_e(c)}</td><td>{_e(describe_dtc(c))}</td><td>{_e(s)}</td></tr>"
        for c, s in dtcs
    ) or "<tr><td colspan='3'>Brak zapisanych błędów</td></tr>"
    rows_ready = ""
    if readiness:
        rows_ready = "".join(
            f"<tr><td>{_e(n)}</td><td class='{'ok' if ok else 'warn'}'>"
            f"{'gotowy' if ok else 'niegotowy'}</td></tr>"
            for n, ok in readiness.get("tests", [])
        )
    rows_live = "".join(
        f"<tr><td>{_e(LIVE_PIDS[p][0])}</td><td>{_e(v)} {_e(LIVE_PIDS[p][1])}</td></tr>"
        for p, v in live.items() if p in LIVE_PIDS and v is not None
    )
    doc = f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8"><title>Raport diagnostyczny – {_e(customer.get('name'))}</title>
<style>
body{{font-family:Segoe UI,Arial,sans-serif;color:#1a1a1a;max-width:800px;margin:30px auto;padding:0 24px;font-size:13px}}
h1{{font-size:24px;letter-spacing:2px;margin:0}} h1 span{{color:#c8102e}}
h2{{font-size:15px;border-bottom:2px solid #c8102e;padding-bottom:4px;margin-top:26px}}
.top{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:1px solid #ccc;padding-bottom:12px}}
table{{width:100%;border-collapse:collapse}} td,th{{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e3e3}}
.grid td:first-child{{color:#666;width:35%}} .mono{{font-family:Consolas,monospace}}
.ok{{color:#1d7a3e}} .warn{{color:#b06a00}}
.sign{{margin-top:50px;display:flex;justify-content:space-between}}
.sign div{{border-top:1px solid #999;width:220px;text-align:center;padding-top:6px;color:#555}}
@media print{{button{{display:none}}}}
</style></head><body>
<button onclick="window.print()" style="float:right;padding:8px 14px">Drukuj / zapisz PDF</button>
<div class="top"><div><h1>DIAGNOSTICA <span>159</span></h1><div>Raport diagnostyczny</div></div>
<div style="text-align:right"><b>{_e(diag_name)}</b><br>{now}</div></div>
<h2>Klient</h2><table class="grid">
<tr><td>Imię i nazwisko</td><td>{_e(customer.get('name'))}</td></tr>
<tr><td>Telefon</td><td>{_e(customer.get('phone'))}</td></tr>
<tr><td>E-mail</td><td>{_e(customer.get('email'))}</td></tr></table>
<h2>Pojazd</h2><table class="grid">
<tr><td>Samochód</td><td>{_e(customer.get('car') or vehicle.get('car'))}</td></tr>
<tr><td>VIN</td><td class="mono">{_e(vehicle.get('vin') or customer.get('vin'))}</td></tr>
<tr><td>Nr rejestracyjny</td><td>{_e(customer.get('plate'))}</td></tr>
<tr><td>Przebieg</td><td>{_e(customer.get('mileage'))}</td></tr>
<tr><td>Sterownik</td><td>{_e(vehicle.get('ecu'))}</td></tr>
<tr><td>Protokół</td><td>{_e(vehicle.get('protocol'))}</td></tr></table>
<h2>Kody błędów</h2><table><tr><th>Kod</th><th>Opis</th><th>Status</th></tr>{rows_dtc}</table>
{'<h2>Gotowość systemów</h2><table>' + rows_ready + '</table>' if rows_ready else ''}
{'<h2>Parametry w chwili badania</h2><table class="grid">' + rows_live + '</table>' if rows_live else ''}
<h2>Uwagi</h2><p>{_e(notes)}</p>
<div class="sign"><div>Podpis klienta</div><div>{_e(diag_name)}</div></div>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(doc)
    return path
