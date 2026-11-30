"""Baza klientów i historii wizyt (SQLite, plik obok programu)."""
import sqlite3
from datetime import datetime


class Database:
    def __init__(self, path):
        self.con = sqlite3.connect(path)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(
            """
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT, email TEXT, plate TEXT,
                vin TEXT, car TEXT, mileage TEXT, notes TEXT,
                created TEXT
            );
            CREATE TABLE IF NOT EXISTS visits (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER REFERENCES customers(id) ON DELETE CASCADE,
                date TEXT, work TEXT, codes TEXT
            );
            """
        )
        self.con.commit()

    FIELDS = ("name", "phone", "email", "plate", "vin", "car", "mileage", "notes")

    def save_customer(self, data, cid=None):
        values = [data.get(f, "") for f in self.FIELDS]
        if cid:
            sets = ", ".join(f"{f}=?" for f in self.FIELDS)
            self.con.execute(f"UPDATE customers SET {sets} WHERE id=?", values + [cid])
        else:
            cur = self.con.execute(
                f"INSERT INTO customers ({', '.join(self.FIELDS)}, created) "
                f"VALUES ({', '.join('?' * len(self.FIELDS))}, ?)",
                values + [datetime.now().strftime("%Y-%m-%d %H:%M")],
            )
            cid = cur.lastrowid
        self.con.commit()
        return cid

    def delete_customer(self, cid):
        self.con.execute("DELETE FROM visits WHERE customer_id=?", (cid,))
        self.con.execute("DELETE FROM customers WHERE id=?", (cid,))
        self.con.commit()

    def search(self, text=""):
        like = f"%{text}%"
        return self.con.execute(
            "SELECT * FROM customers WHERE name LIKE ? OR vin LIKE ? OR plate LIKE ? "
            "OR phone LIKE ? ORDER BY id DESC",
            (like, like, like, like),
        ).fetchall()

    def get(self, cid):
        return self.con.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()

    def find_by_vin(self, vin):
        return self.con.execute("SELECT * FROM customers WHERE vin=? ORDER BY id DESC",
                                (vin,)).fetchone()

    def add_visit(self, cid, work, codes):
        self.con.execute(
            "INSERT INTO visits (customer_id, date, work, codes) VALUES (?, ?, ?, ?)",
            (cid, datetime.now().strftime("%Y-%m-%d %H:%M"), work, codes),
        )
        self.con.commit()

    def visits(self, cid):
        return self.con.execute(
            "SELECT * FROM visits WHERE customer_id=? ORDER BY id DESC", (cid,)
        ).fetchall()
