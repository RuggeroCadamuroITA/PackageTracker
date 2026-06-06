#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PackageTracker - Track your packages with a modern GUI
Single-file application, built with customtkinter
"""

import customtkinter as ctk
import json
import os
import threading
import requests
import time
import re
import sys
import webbrowser
from datetime import datetime, timedelta
from tkinter import messagebox, filedialog
from PIL import Image
from io import BytesIO

# ─── Config ────────────────────────────────────────────────────────────────
APP_NAME = "PackageTracker"
DATA_DIR = os.path.join(os.environ.get('APPDATA', os.path.expanduser('~')), APP_NAME)
os.makedirs(DATA_DIR, exist_ok=True)
DATA_FILE = os.path.join(DATA_DIR, 'packages.json')
SETTINGS_FILE = os.path.join(DATA_DIR, 'settings.json')

# Theme colors
COLORS = {
    'bg': '#0d0d1a',
    'surface': '#1a1a2e',
    'card': '#16213e',
    'card_hover': '#1a2744',
    'accent': '#7C4DFF',
    'accent_hover': '#651FFF',
    'accent_glow': '#9C7CFF',
    'neon': '#00D4AA',
    'neon_hover': '#00B894',
    'danger': '#FF4757',
    'danger_hover': '#C0392B',
    'warning': '#FFA502',
    'success': '#2ED573',
    'text': '#E8E8E8',
    'text_secondary': '#8888AA',
    'text_dim': '#555577',
    'border': '#2a2a4a',
}

# 17Track carrier codes
CARRIERS = {
    100002: "Cainiao",
    100003: "Deutsche Post DHL",
    100005: "FedEx",
    100006: "UPS",
    100007: "China Post",
    100008: "USPS",
    100028: "DHL eCommerce",
    100047: "AliExpress Standard Shipping",
    100049: "Yanwen",
    100053: "SunYou",
    100060: "4PX",
    100107: "DHL Global Mail",
    100114: "ePacket",
    100127: "SF Express",
    100161: "Pony Express",
    200001: "DHL Express",
    200005: "TNT",
    300005: "Correos",
    300016: "PostNL",
    300021: "DPD",
    300053: "Hermes",
    300106: "GLS",
}

# Status emoji + text
STATUS_INFO = {
    0: ("📦", "Registrato",        COLORS['warning']),
    1: ("📬", "In transito",       COLORS['accent_glow']),
    2: ("❌", "Consegna fallita",  COLORS['danger']),
    3: ("🌍", "In transito",       COLORS['accent_glow']),
    4: ("✅", "Consegnato",        COLORS['success']),
    5: ("⚠️", "Eccezione",         COLORS['warning']),
    6: ("⏸️", "Scaduto",           COLORS['text_dim']),
    7: ("🚚", "In consegna",       COLORS['neon']),
    8: ("❓", "Non trovato",       COLORS['text_secondary']),
    9: ("📮", "In punto ritiro",   COLORS['warning']),
    10: ("✅", "Ritirato",         COLORS['success']),
    11: ("🔄", "In reso",          COLORS['warning']),
    12: ("↩️", "Restituito",       COLORS['text_dim']),
    13: ("🏛️", "In dogana",       COLORS['warning']),
}

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


# ─── Tracker Engine ──────────────────────────────────────────────────────
class TrackerEngine:
    """Handles all tracking API calls to 17track.net"""

    BASE_URL = "https://t.17track.net"
    API_URL = f"{BASE_URL}/track/track"

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                           "AppleWebKit/537.36 (KHTML, like Gecko) "
                           "Chrome/124.0.0.0 Safari/537.36"),
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9,it;q=0.8",
            "Origin": self.BASE_URL,
            "Referer": f"{self.BASE_URL}/en",
        })
        self._cookies_initialized = False
        self.last_error = None

    def _init_cookies(self):
        if self._cookies_initialized:
            return True
        try:
            r = self.session.get(f"{self.BASE_URL}/en", timeout=10)
            self._cookies_initialized = r.status_code == 200
            return self._cookies_initialized
        except Exception as e:
            self.last_error = str(e)
        return False

    def track(self, number, retries=2):
        """Track a single package number. Returns dict with tracking data."""
        if not self._init_cookies():
            return {"error": f"Connessione fallita: {self.last_error}"}

        for attempt in range(retries + 1):
            try:
                # Register the number
                reg_resp = self.session.post(
                    f"{self.API_URL}/register/v3",
                    json=[{"number": number}],
                    timeout=10,
                )
                if reg_resp.status_code != 200:
                    if attempt < retries:
                        time.sleep(1)
                        continue
                    return {"error": f"Registrazione fallita ({reg_resp.status_code})"}

                # Wait briefly for data
                time.sleep(1.5)

                # Get tracking info
                info_resp = self.session.post(
                    f"{self.API_URL}/getTrackInfo/v3",
                    json=[{"number": number}],
                    timeout=10,
                )

                if info_resp.status_code != 200:
                    return {"error": f"API error ({info_resp.status_code})"}

                data = info_resp.json()
                return self._parse_response(data, number)

            except requests.exceptions.Timeout:
                if attempt < retries:
                    time.sleep(1)
                    continue
                return {"error": "Timeout - il server non risponde"}
            except requests.exceptions.ConnectionError:
                if attempt < retries:
                    time.sleep(1)
                    continue
                return {"error": "Errore di connessione"}
            except json.JSONDecodeError:
                return {"error": "Risposta API non valida"}
            except Exception as e:
                return {"error": str(e)}

        return {"error": "Tentativi esauriti"}

    def _parse_response(self, data, number):
        """Parse the 17Track API response into a structured dict."""
        track_data = data.get("data", [])
        if not track_data:
            return {"error": "Nessun dato ricevuto"}

        item = track_data[0]
        if not item:
            return {"error": "Tracciamento non trovato"}

        # Check for API-level errors
        if "error" in item and item["error"]:
            return {"error": item["error"]}

        carrier = item.get("carrier", 0)
        state = item.get("state", 8)
        state_text = item.get("stateText", "")

        # Parse tracking events
        tracking = item.get("tracking", {}) or {}
        events_raw = tracking.get("events", []) or []
        events = []
        for ev in events_raw:
            events.append({
                "date": ev.get("time", ""),
                "location": ev.get("location", ""),
                "description": ev.get("description", ""),
                "status": ev.get("statusCode", ""),
            })

        last_event = tracking.get("subTitle", "")
        last_time = tracking.get("time", "")

        return {
            "number": item.get("number", number),
            "carrier_code": carrier,
            "carrier": CARRIERS.get(carrier, f"Carrier #{carrier}"),
            "state": state,
            "state_text": state_text or STATUS_INFO.get(state, ["", "Sconosciuto", ""])[1],
            "events": events,
            "last_event": last_event,
            "last_time": last_time,
            "origin": tracking.get("originCountry", ""),
            "destination": tracking.get("destinationCountry", ""),
            "error": None,
        }


# ─── Storage ───────────────────────────────────────────────────────────────
class PackageStore:
    """Manages persistent storage of package data."""

    def __init__(self):
        self.packages = {}  # tracking_number -> dict
        self.load()

    def load(self):
        try:
            if os.path.exists(DATA_FILE):
                with open(DATA_FILE, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                self.packages = data.get('packages', {})
        except Exception as e:
            print(f"Load error: {e}")
            self.packages = {}

    def save(self):
        try:
            with open(DATA_FILE, 'w', encoding='utf-8') as f:
                json.dump({'packages': self.packages}, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"Save error: {e}")

    def add(self, number, name=""):
        number = number.strip()
        if not number:
            return False, "Inserisci un codice di tracciamento"

        if number in self.packages:
            return False, "Questo codice esiste già!"

        self.packages[number] = {
            "number": number,
            "name": name or "",
            "added": datetime.now().isoformat(),
            "last_updated": None,
            "carrier": "",
            "carrier_code": 0,
            "state": 8,
            "state_text": "In attesa...",
            "last_event": "",
            "last_time": "",
            "events": [],
            "origin": "",
            "destination": "",
        }
        self.save()
        return True, "Aggiunto!"

    def remove(self, number):
        if number in self.packages:
            del self.packages[number]
            self.save()
            return True
        return False

    def update(self, number, track_result):
        if number not in self.packages:
            return

        pkg = self.packages[number]
        if track_result.get("error"):
            pkg["state"] = 8
            pkg["state_text"] = track_result["error"]
            pkg["last_updated"] = datetime.now().isoformat()
            self.save()
            return

        pkg["carrier"] = track_result.get("carrier", "")
        pkg["carrier_code"] = track_result.get("carrier_code", 0)
        pkg["state"] = track_result.get("state", 8)
        pkg["state_text"] = track_result.get("state_text", "")
        pkg["last_event"] = track_result.get("last_event", "")
        pkg["last_time"] = track_result.get("last_time", "")
        pkg["events"] = track_result.get("events", [])
        pkg["origin"] = track_result.get("origin", "")
        pkg["destination"] = track_result.get("destination", "")
        pkg["last_updated"] = datetime.now().isoformat()
        self.save()

    def set_name(self, number, name):
        if number in self.packages:
            self.packages[number]["name"] = name
            self.save()

    def get_all(self):
        return list(self.packages.values())

    def get(self, number):
        return self.packages.get(number)


# ─── UI Components ─────────────────────────────────────────────────────────
class PackageCard(ctk.CTkFrame):
    """A card widget representing a single package."""

    def __init__(self, parent, package, on_delete, on_click, on_rename):
        super().__init__(
            parent,
            fg_color=COLORS['card'],
            corner_radius=12,
            border_width=1,
            border_color=COLORS['border'],
            height=100,
        )
        self.package = package
        self.on_delete_cb = on_delete
        self.on_click_cb = on_click
        self.on_rename_cb = on_rename
        self._bind_hover()
        self._build()

    def _bind_hover(self):
        self.bind("<Enter>", lambda e: self.configure(fg_color=COLORS['card_hover']))
        self.bind("<Leave>", lambda e: self.configure(fg_color=COLORS['card']))
        for child in self.winfo_children():
            child.bind("<Enter>", lambda e: self.configure(fg_color=COLORS['card_hover']), add="+")
            child.bind("<Leave>", lambda e: self.configure(fg_color=COLORS['card']), add="+")

    def _build(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=0)  # status dot column
        self.grid_columnconfigure(2, weight=1)  # info column
        self.grid_columnconfigure(3, weight=0)  # delete button column
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        pkg = self.package
        state = pkg.get("state", 8)
        emoji, _, color = STATUS_INFO.get(state, ("❓", "Sconosciuto", COLORS['text_secondary']))

        # Left - number badge
        num_badge = ctk.CTkLabel(
            self, text=f"#{str(pkg.get('number', ''))[-6:]}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=COLORS['text_secondary'],
            width=60,
        )
        num_badge.grid(row=0, column=0, rowspan=2, padx=(12, 4), pady=4, sticky="nsw")

        # Status indicator dot
        status_dot = ctk.CTkLabel(
            self, text=emoji, font=ctk.CTkFont(size=22),
            text_color=color, width=36,
        )
        status_dot.grid(row=0, column=1, rowspan=2, padx=(0, 6), pady=4, sticky="w")

        # Name (clickable to rename)
        name_text = pkg.get("name", "") or "Senza nome"
        self.name_label = ctk.CTkLabel(
            self, text=name_text,
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=COLORS['text'],
            anchor="w",
            cursor="hand2",
        )
        self.name_label.grid(row=0, column=2, padx=(0, 8), pady=(8, 0), sticky="nsw")
        self.name_label.bind("<Button-1>", lambda e: self._start_rename())

        # Tracking number + carrier line
        number_display = pkg.get("number", "")
        carrier_info = pkg.get("carrier", "")
        info_text = f"{number_display}"
        if carrier_info:
            info_text += f"  |  {carrier_info}"

        self.info_label = ctk.CTkLabel(
            self, text=info_text,
            font=ctk.CTkFont(size=11),
            text_color=COLORS['text_secondary'],
            anchor="w",
        )
        self.info_label.grid(row=1, column=2, padx=(0, 8), pady=(0, 4), sticky="nsw")

        # Status badge right side
        state_text = pkg.get("state_text", "")
        status_badge = ctk.CTkLabel(
            self, text=f"{emoji} {state_text}",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=color,
            fg_color=f"{color}15",
            corner_radius=6,
            padx=8, pady=4,
        )
        status_badge.place(relx=1.0, rely=0.22, anchor="ne", x=-40)

        # Last event line
        last_ev = pkg.get("last_event", "")
        if last_ev:
            ev_label = ctk.CTkLabel(
                self, text=f"▸ {last_ev[:60]}{'…' if len(last_ev) > 60 else ''}",
                font=ctk.CTkFont(size=10),
                text_color=COLORS['text_dim'],
                anchor="w",
            )
            ev_label.grid(row=1, column=2, padx=(0, 8), pady=(12, 4), sticky="sw")

        # Last updated time
        updated = pkg.get("last_updated", pkg.get("added", ""))
        if updated:
            try:
                dt = datetime.fromisoformat(updated)
                time_since = self._time_ago(dt)
                time_label = ctk.CTkLabel(
                    self, text=time_since,
                    font=ctk.CTkFont(size=9),
                    text_color=COLORS['text_dim'],
                )
                time_label.place(relx=1.0, rely=0.74, anchor="ne", x=-12)
            except:
                pass

        # Right - Delete button
        del_btn = ctk.CTkButton(
            self, text="✕",
            width=28, height=28,
            corner_radius=14,
            fg_color="transparent",
            hover_color=COLORS['danger_hover'],
            text_color=COLORS['text_secondary'],
            font=ctk.CTkFont(size=14, weight="bold"),
            command=lambda: self.on_delete_cb(pkg.get("number", "")),
        )
        del_btn.place(relx=1.0, rely=0.08, anchor="ne", x=-8)

        # Make whole card clickable for details
        self.bind("<Button-1>", lambda e: self.on_click_cb(pkg.get("number", "")))
        self.name_label.bind("<Button-1>", lambda e: self._start_rename(), add="+")

    def _start_rename(self):
        current = self.package.get("name", "")
        dialog = RenameDialog(self, current, self.package.get("number", ""))
        self.wait_window(dialog)
        if dialog.result is not None:
            self.on_rename_cb(self.package.get("number", ""), dialog.result)
            self.name_label.configure(text=dialog.result or "Senza nome")

    @staticmethod
    def _time_ago(dt):
        diff = datetime.now() - dt
        if diff.days > 30:
            months = diff.days // 30
            return f"{months}m fa"
        if diff.days > 0:
            return f"{diff.d}d fa"
        if diff.seconds >= 3600:
            return f"{diff.seconds // 3600}h fa"
        if diff.seconds >= 60:
            return f"{diff.seconds // 60}min fa"
        return "ora"

    def refresh(self, package):
        self.package = package
        # Rebuild is simplest for clean update
        for w in self.winfo_children():
            w.destroy()
        self._build()


class RenameDialog(ctk.CTkToplevel):
    def __init__(self, parent, current, number):
        super().__init__(parent)
        self.result = None
        self.number = number

        self.title("Rinomina pacco")
        self.geometry("380x180")
        self.resizable(False, False)
        self.configure(fg_color=COLORS['bg'])
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        px = parent.winfo_x() + (parent.winfo_width() - 380) // 2
        py = parent.winfo_y() + (parent.winfo_height() - 180) // 2
        self.geometry(f"+{px}+{py}")

        # Content
        ctk.CTkLabel(
            self, text=f"Assegna un nome al pacco",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=COLORS['text'],
        ).pack(pady=(16, 0))

        ctk.CTkLabel(
            self, text=number,
            font=ctk.CTkFont(size=11),
            text_color=COLORS['text_secondary'],
        ).pack(pady=(0, 8))

        self.entry = ctk.CTkEntry(
            self, width=300, height=36,
            font=ctk.CTkFont(size=13),
            fg_color=COLORS['surface'],
            border_color=COLORS['accent'],
            placeholder_text="es. Batterie LiPo 3S",
        )
        self.entry.pack(pady=4)
        self.entry.insert(0, current)
        self.entry.focus_set()
        self.entry.bind("<Return>", lambda e: self._confirm())

        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(pady=(8, 0))

        ctk.CTkButton(
            btn_frame, text="Annulla",
            fg_color=COLORS['surface'],
            hover_color=COLORS['border'],
            text_color=COLORS['text_secondary'],
            width=100, height=32,
            command=self.destroy,
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            btn_frame, text="Salva",
            fg_color=COLORS['accent'],
            hover_color=COLORS['accent_hover'],
            text_color="white",
            width=100, height=32,
            command=self._confirm,
        ).pack(side="left", padx=6)

    def _confirm(self):
        self.result = self.entry.get().strip()
        self.destroy()


class PackageDetailWindow(ctk.CTkToplevel):
    """Detail popup with full tracking timeline."""

    def __init__(self, parent, package):
        super().__init__(parent)
        self.package = package
        self.title(f"Dettagli - {package.get('number', '')}")
        self.geometry("520x520")
        self.minsize(400, 300)
        self.configure(fg_color=COLORS['bg'])
        self.transient(parent)
        self.grab_set()

        self._build()

    def _build(self):
        pkg = self.package
        number = pkg.get("number", "")
        state = pkg.get("state", 8)
        emoji, _, color = STATUS_INFO.get(state, ("❓", "", COLORS['text_secondary']))

        # Header
        header = ctk.CTkFrame(self, fg_color=COLORS['surface'], corner_radius=12)
        header.pack(fill="x", padx=14, pady=(14, 0))

        # Name + number
        name = pkg.get("name", "") or "Senza nome"
        ctk.CTkLabel(
            header, text=name,
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=COLORS['text'],
        ).pack(pady=(12, 0))

        ctk.CTkLabel(
            header, text=number,
            font=ctk.CTkFont(size=13),
            text_color=COLORS['text_secondary'],
        ).pack(pady=(0, 4))

        # Status badge
        status_frame = ctk.CTkFrame(header, fg_color=f"{color}20", corner_radius=8)
        status_frame.pack(pady=(0, 8))

        state_text = pkg.get("state_text", "")
        ctk.CTkLabel(
            status_frame, text=f"{emoji}  {state_text}",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=color,
        ).pack(padx=14, pady=6)

        # Info grid
        info_frame = ctk.CTkFrame(self, fg_color=COLORS['surface'], corner_radius=12)
        info_frame.pack(fill="x", padx=14, pady=(8, 0))

        info_items = [
            ("Corriere", pkg.get("carrier", "—")),
            ("Origine", pkg.get("origin", "—")),
            ("Destinazione", pkg.get("destination", "—")),
            ("Ultimo aggiornamento", self._fmt_date(pkg.get("last_updated", ""))),
            ("Aggiunto il", self._fmt_date(pkg.get("added", ""))),
        ]

        for i, (label, value) in enumerate(info_items):
            f = ctk.CTkFrame(info_frame, fg_color="transparent")
            f.pack(fill="x", padx=14, pady=(4 if i == 0 else 0, 0))

            ctk.CTkLabel(
                f, text=label, width=120,
                font=ctk.CTkFont(size=11, weight="bold"),
                text_color=COLORS['text_secondary'],
                anchor="w",
            ).pack(side="left")

            ctk.CTkLabel(
                f, text=value,
                font=ctk.CTkFont(size=11),
                text_color=COLORS['text'],
                anchor="w",
            ).pack(side="left", padx=(8, 0))

            if i < len(info_items) - 1:
                ctk.CTkFrame(f, height=1, fg_color=COLORS['border']).pack(
                    fill="x", pady=(6, 0))

        # Timeline
        timeline_frame = ctk.CTkScrollableFrame(
            self, fg_color=COLORS['surface'], corner_radius=12,
            scrollbar_button_color=COLORS['accent'],
        )
        timeline_frame.pack(fill="both", expand=True, padx=14, pady=(8, 14))

        events = pkg.get("events", [])
        if events:
            ctk.CTkLabel(
                timeline_frame, text="📋 Timeline",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=COLORS['text'],
            ).pack(pady=(10, 4), padx=6, anchor="w")

            for i, ev in enumerate(events):
                ev_frame = ctk.CTkFrame(timeline_frame, fg_color="transparent")
                ev_frame.pack(fill="x", padx=6, pady=2)

                # Dot + line
                dot_frame = ctk.CTkFrame(ev_frame, fg_color="transparent", width=20)
                dot_frame.pack(side="left", fill="y")
                dot_frame.pack_propagate(False)

                is_first = i == 0
                dot_color = color if is_first else COLORS['text_dim']
                ctk.CTkLabel(
                    dot_frame, text="●" if is_first else "○",
                    font=ctk.CTkFont(size=10),
                    text_color=dot_color,
                ).pack(pady=(4, 0))

                # Event content
                ev_content = ctk.CTkFrame(ev_frame, fg_color="transparent")
                ev_content.pack(side="left", fill="x", expand=True, padx=(6, 0))

                ev_date = self._fmt_date(ev.get("date", ""))
                ctk.CTkLabel(
                    ev_content, text=ev_date,
                    font=ctk.CTkFont(size=10, weight="bold"),
                    text_color=dot_color,
                    anchor="w",
                ).pack(fill="x")

                ev_desc = ev.get("description", "")
                ctk.CTkLabel(
                    ev_content, text=ev_desc,
                    font=ctk.CTkFont(size=11),
                    text_color=COLORS['text'],
                    anchor="w",
                    wraplength=380,
                ).pack(fill="x")

                ev_loc = ev.get("location", "")
                if ev_loc:
                    ctk.CTkLabel(
                        ev_content, text=f"📍 {ev_loc}",
                        font=ctk.CTkFont(size=10),
                        text_color=COLORS['text_secondary'],
                        anchor="w",
                    ).pack(fill="x")

                # Separator line except last
                if i < len(events) - 1:
                    ctk.CTkFrame(ev_content, height=1, fg_color=COLORS['border']).pack(
                        fill="x", pady=(6, 0))
        else:
            ctk.CTkLabel(
                timeline_frame, text="Nessun evento di tracciamento disponibile",
                font=ctk.CTkFont(size=12),
                text_color=COLORS['text_secondary'],
            ).pack(pady=(20, 0))

        # Track now button
        ctk.CTkButton(
            self, text="🔄  Aggiorna tracciamento",
            fg_color=COLORS['accent'],
            hover_color=COLORS['accent_hover'],
            text_color="white",
            height=38,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._track_now(),
        ).pack(pady=(0, 14), padx=14, fill="x")

    def _track_now(self):
        self.destroy()

    @staticmethod
    def _fmt_date(iso_str):
        if not iso_str:
            return "—"
        try:
            dt = datetime.fromisoformat(iso_str)
            return dt.strftime("%d/%m/%Y %H:%M")
        except:
            return iso_str[:19]


# ─── Main Application ──────────────────────────────────────────────────────
class PackageTrackerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.store = PackageStore()
        self.engine = TrackerEngine()
        self._tracking_in_progress = False
        self._current_detail_number = None

        # Window setup
        self.title("📦 PackageTracker")
        self.geometry("680x700")
        self.minsize(480, 500)
        self.configure(fg_color=COLORS['bg'])

        # Build UI
        self._build_topbar()
        self._build_card_list()

        # Load packages
        self._render_cards()

        # Start initial tracking in background
        self.after(500, self._auto_track_all)

        # Bind close
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_topbar(self):
        top = ctk.CTkFrame(self, fg_color=COLORS['surface'], corner_radius=0, height=60)
        top.pack(fill="x", padx=0, pady=0)
        top.pack_propagate(False)

        ctk.CTkLabel(
            top, text="📦  PackageTracker",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=COLORS['text'],
        ).pack(side="left", padx=(16, 0), pady=12)

        # Add button + input in a frame
        add_frame = ctk.CTkFrame(top, fg_color="transparent")
        add_frame.pack(side="right", padx=12, pady=8)

        self.add_entry = ctk.CTkEntry(
            add_frame, width=240, height=34,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS['bg'],
            border_color=COLORS['accent'],
            border_width=1,
            placeholder_text="Codice tracciamento...",
        )
        self.add_entry.pack(side="left", padx=(0, 6))
        self.add_entry.bind("<Return>", lambda e: self._add_package())

        self.add_btn = ctk.CTkButton(
            add_frame, text="+ Aggiungi",
            width=90, height=34,
            corner_radius=8,
            fg_color=COLORS['accent'],
            hover_color=COLORS['accent_hover'],
            text_color="white",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._add_package,
        )
        self.add_btn.pack(side="left")

        # Refresh all button
        self.refresh_btn = ctk.CTkButton(
            top, text="🔄",
            width=34, height=34,
            corner_radius=8,
            fg_color=COLORS['surface'],
            hover_color=COLORS['border'],
            text_color=COLORS['text'],
            font=ctk.CTkFont(size=16),
            command=self._track_all_threaded,
        )
        self.refresh_btn.pack(side="right", padx=(0, 6), pady=8)

    def _build_card_list(self):
        # Container
        self.list_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS['bg'],
            scrollbar_button_color=COLORS['accent'],
            scrollbar_button_hover_color=COLORS['accent_hover'],
            corner_radius=0,
        )
        self.list_frame.pack(fill="both", expand=True, padx=0, pady=0)

        self.cards = {}  # number -> card widget

    def _render_cards(self):
        """Rebuild all card widgets from stored data."""
        for w in self.list_frame.winfo_children():
            w.destroy()
        self.cards.clear()

        packages = self.store.get_all()
        if not packages:
            # Empty state
            empty_frame = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            empty_frame.pack(expand=True, fill="both", pady=80)

            ctk.CTkLabel(
                empty_frame,
                text="📦",
                font=ctk.CTkFont(size=48),
            ).pack(pady=(0, 8))

            ctk.CTkLabel(
                empty_frame,
                text="Nessun pacco tracciato",
                font=ctk.CTkFont(size=16, weight="bold"),
                text_color=COLORS['text_secondary'],
            ).pack()

            ctk.CTkLabel(
                empty_frame,
                text='Inserisci un codice sopra e clicca "+ Aggiungi"',
                font=ctk.CTkFont(size=12),
                text_color=COLORS['text_dim'],
            ).pack(pady=(4, 0))
            return

        # Sort by last_updated descending (newest first), then by added
        sorted_pkgs = sorted(
            packages,
            key=lambda p: (
                p.get("last_updated") or p.get("added") or "",
                p.get("added") or "",
            ),
            reverse=True,
        )

        for pkg in sorted_pkgs:
            card = PackageCard(
                self.list_frame,
                pkg,
                on_delete=self._delete_package,
                on_click=self._show_details,
                on_rename=self._rename_package,
            )
            card.pack(fill="x", padx=8, pady=(4, 0))
            self.cards[pkg["number"]] = card

    def _add_package(self):
        number = self.add_entry.get().strip()
        if not number:
            return

        # Auto-detect multiple numbers (paste batch)
        numbers = re.split(r'[\s,;]+', number.strip())
        for num in numbers:
            num = num.strip()
            if num:
                success, msg = self.store.add(num)
                if success:
                    self._show_toast(f"✅ {num[-12:]} aggiunto")
                else:
                    if "esiste già" in msg:
                        self._show_toast(f"⚠️ {num[-12:]} già presente")
                    else:
                        self._show_toast(f"❌ {msg}")

        self.add_entry.delete(0, "end")
        self._render_cards()
        # Auto-track new packages
        for num in numbers:
            num = num.strip()
            if num and num in self.store.packages:
                self._track_single(num)

    def _delete_package(self, number):
        if messagebox.askyesno(
            "Conferma eliminazione",
            f"Eliminare il tracciamento per\n{number}?",
            icon="warning",
        ):
            self.store.remove(number)
            self._render_cards()
            self._show_toast(f"🗑️ {number[-12:]} eliminato")

    def _rename_package(self, number, new_name):
        self.store.set_name(number, new_name)
        # Card is already updated via dialog

    def _show_details(self, number):
        pkg = self.store.get(number)
        if pkg:
            PackageDetailWindow(self, pkg)

    def _track_single(self, number):
        """Track a single package in a background thread and update UI."""
        def worker():
            pkg = self.store.get(number)
            if not pkg:
                return

            # Update card status to "tracking..."
            pkg["state_text"] = "⏳ Cerco..."
            pkg["state"] = 0
            self.store.save()

            result = self.engine.track(number)
            self.store.update(number, result)

            # Refresh UI on main thread
            self.after(0, self._update_card, number)

        threading.Thread(target=worker, daemon=True).start()

    def _track_all_threaded(self):
        """Track all packages in a background thread."""
        if self._tracking_in_progress:
            self._show_toast("⚠️ Tracciamento già in corso")
            return

        def worker():
            self._tracking_in_progress = True
            self.after(0, lambda: self.refresh_btn.configure(text="⏳", state="disabled"))

            packages = self.store.get_all()
            for i, pkg in enumerate(packages):
                number = pkg["number"]
                result = self.engine.track(number)
                self.store.update(number, result)
                self.after(0, self._update_card, number)

                # Show progress
                self.after(0, lambda c=i+1, t=len(packages): self._show_toast(
                    f"📡 Tracciato {c}/{t}", timeout=1
                ))

            self._tracking_in_progress = False
            self.after(0, lambda: self.refresh_btn.configure(text="🔄", state="normal"))
            self.after(0, lambda: self._show_toast(f"✅ {len(packages)} pacchi aggiornati"))

        threading.Thread(target=worker, daemon=True).start()

    def _auto_track_all(self):
        """Auto-track on startup, without blocking."""
        def worker():
            packages = self.store.get_all()
            for i, pkg in enumerate(packages):
                number = pkg["number"]
                # Only track if never tracked or older than 30 min
                last_upd = pkg.get("last_updated")
                if last_upd:
                    try:
                        dt = datetime.fromisoformat(last_upd)
                        if datetime.now() - dt < timedelta(minutes=30):
                            continue
                    except:
                        pass

                result = self.engine.track(number)
                self.store.update(number, result)
                self.after(0, self._update_card, number)

            self.after(0, lambda: self._show_toast("✅ Tracciamento completato", timeout=2))

        threading.Thread(target=worker, daemon=True).start()

    def _update_card(self, number):
        """Refresh a single card widget."""
        pkg = self.store.get(number)
        if pkg and number in self.cards:
            self.cards[number].refresh(pkg)

    def _show_toast(self, message, timeout=2):
        """Show a temporary toast notification."""
        toast = ctk.CTkLabel(
            self, text=message,
            font=ctk.CTkFont(size=12),
            fg_color=COLORS['surface'],
            text_color=COLORS['text'],
            corner_radius=8,
            padx=12, pady=6,
        )
        toast.place(relx=0.5, rely=0.1, anchor="n")
        toast.after(int(timeout * 1000), toast.destroy)

    def _on_close(self):
        self.store.save()
        self.destroy()


# ─── Entry Point ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    app = PackageTrackerApp()
    app.mainloop()
