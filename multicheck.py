#!/usr/bin/env python3
"""Account Multi-Checker.

A desktop GUI tool to check the status of Xtream Codes IPTV accounts
(``username:password``) against a single panel/server.

It is meant for panel owners and resellers to validate the accounts they
manage: for each account it reads the status, expiry date, connection limit
and number of active connections via the standard ``player_api.php`` endpoint.
It does not guess or brute-force passwords -- you must supply the exact
credentials for each account.
"""

import csv
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Lock

import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext, filedialog

import requests

APP_TITLE = "Account Multi-Checker"
DEFAULT_THREADS = 50
MAX_THREADS = 300
REQUEST_TIMEOUT = 15

# category -> (display label, foreground color, row background color)
CATEGORY_STYLE = {
    "active":   ("Active",   "#0f7a34", "#e8f6ec"),
    "expired":  ("Expired",  "#9a5b00", "#fcf1de"),
    "banned":   ("Banned",   "#8a1f1f", "#fbe9e9"),
    "disabled": ("Disabled", "#8a1f1f", "#fbe9e9"),
    "invalid":  ("Invalid",  "#8a1f1f", "#fbe9e9"),
    "error":    ("Error",    "#555555", "#f0f0f0"),
}
# which categories count as "dead" in the statistics line
DEAD_CATEGORIES = {"banned", "disabled", "invalid", "error"}


# --------------------------------------------------------------------------
# Logic (kept free of Tk so it can be unit-tested)
# --------------------------------------------------------------------------

def unix_to_date(value):
    """Convert a unix timestamp to a readable date; 0/empty means unlimited."""
    try:
        if value in (None, "", "0", 0):
            return "Unlimited"
        return datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M")
    except (ValueError, TypeError, OSError, OverflowError):
        return "Invalid date"


def normalize_server(server):
    """Trim the server URL and add a scheme if the user left it out."""
    server = (server or "").strip().rstrip("/")
    if server and not server.startswith(("http://", "https://")):
        server = "http://" + server
    return server


def classify(user_info):
    """Map an Xtream ``user_info`` dict to a ``(category, status_text)`` pair."""
    if not user_info or str(user_info.get("auth", "1")) == "0":
        return "invalid", "Invalid credentials"

    status = str(user_info.get("status", "")).strip() or "Unknown"
    low = status.lower()

    expired_by_date = False
    exp_raw = user_info.get("exp_date")
    try:
        if exp_raw not in (None, "", "0", 0):
            expired_by_date = int(exp_raw) < datetime.now().timestamp()
    except (ValueError, TypeError):
        pass

    if "ban" in low:
        return "banned", status
    if "disab" in low:
        return "disabled", status
    if low == "expired" or expired_by_date:
        return "expired", "Expired" if low != "expired" else status
    if low == "active":
        return "active", status
    return "error", status


def check_single_account(server, username, password):
    """Query one account and return a normalized result dict."""
    result = {
        "username": username,
        "password": password,
        "status": "",
        "expire_date": "N/A",
        "active_cons": "N/A",
        "max_connections": "N/A",
        "trial": "N/A",
        "category": "error",
    }
    url = f"{server}/player_api.php"
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "*/*", "Pragma": "no-cache"}
    params = {"username": username, "password": password}

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except requests.exceptions.RequestException as exc:
        result["status"] = f"Error: {type(exc).__name__}"
        return result
    except ValueError:
        result["status"] = "Error: bad response"
        return result

    user_info = data.get("user_info", {}) if isinstance(data, dict) else {}
    category, status_text = classify(user_info)
    result.update({
        "category": category,
        "status": status_text,
        "expire_date": unix_to_date(user_info.get("exp_date")),
        "active_cons": str(user_info.get("active_cons", "N/A")),
        "max_connections": str(user_info.get("max_connections", "N/A")),
        "trial": "Yes" if str(user_info.get("is_trial", "0")) == "1" else "No",
    })
    return result


# --------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------

COLUMNS = (
    ("username", "Username", 150),
    ("password", "Password", 140),
    ("status", "Status", 150),
    ("expire_date", "Expire Date", 140),
    ("active_cons", "Active", 60),
    ("max_connections", "Max", 60),
    ("trial", "Trial", 55),
)


class MultiCheckApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("920x640")
        self.root.minsize(760, 520)

        self.checking = False
        self.results = []          # every result collected so far
        self.lock = Lock()
        self.executor = None
        self.filter_var = tk.StringVar(value="all")

        self._reset_counters()
        self.create_widgets()

    def _reset_counters(self):
        self.total = 0
        self.checked = 0
        self.active = 0
        self.expired = 0
        self.dead = 0

    # ---- widgets ---------------------------------------------------------
    def create_widgets(self):
        main = ttk.Frame(self.root, padding=12)
        main.pack(fill="both", expand=True)

        inp = ttk.LabelFrame(main, text="Input", padding=10)
        inp.pack(fill="x", pady=5)

        ttk.Label(inp, text="Server URL:").grid(row=0, column=0, sticky="w", pady=5)
        self.server_var = tk.StringVar()
        ttk.Entry(inp, textvariable=self.server_var).grid(
            row=0, column=1, sticky="ew", padx=5)
        ttk.Label(inp, text="e.g. http://host:port", foreground="#888").grid(
            row=0, column=2, sticky="w", padx=5)

        ttk.Label(inp, text="Accounts (username:password per line):").grid(
            row=1, column=0, sticky="nw", pady=5)
        self.accounts_text = scrolledtext.ScrolledText(inp, width=60, height=9)
        self.accounts_text.grid(row=1, column=1, columnspan=2, sticky="ew", padx=5, pady=5)
        inp.columnconfigure(1, weight=1)

        # controls
        ctrl = ttk.Frame(main)
        ctrl.pack(fill="x", pady=8)

        ttk.Label(ctrl, text="Threads:").pack(side="left", padx=(0, 4))
        self.thread_var = tk.IntVar(value=DEFAULT_THREADS)
        ttk.Spinbox(ctrl, from_=1, to=MAX_THREADS, textvariable=self.thread_var,
                    width=6).pack(side="left", padx=4)

        self.start_btn = ttk.Button(ctrl, text="Start Check", command=self.start_check)
        self.start_btn.pack(side="left", padx=(16, 4))
        self.stop_btn = ttk.Button(ctrl, text="Stop", command=self.stop_check,
                                   state="disabled")
        self.stop_btn.pack(side="left", padx=4)
        ttk.Button(ctrl, text="Clear", command=self.clear_all).pack(side="left", padx=4)

        self.status_label = ttk.Label(ctrl, text="Ready")
        self.status_label.pack(side="left", padx=16)

        self.progress = ttk.Progressbar(main, mode="determinate")
        self.progress.pack(fill="x", pady=5)

        # filter row
        filt = ttk.Frame(main)
        filt.pack(fill="x", pady=(0, 4))
        ttk.Label(filt, text="Show:").pack(side="left", padx=(0, 6))
        for value, text in (("all", "All"), ("active", "Active only"),
                            ("expired", "Expired"), ("dead", "Dead")):
            ttk.Radiobutton(filt, text=text, value=value, variable=self.filter_var,
                            command=self.apply_filter).pack(side="left", padx=4)

        # results table
        res = ttk.LabelFrame(main, text="Results", padding=8)
        res.pack(fill="both", expand=True)

        col_ids = [c[0] for c in COLUMNS]
        self.tree = ttk.Treeview(res, columns=col_ids, show="headings", height=14)
        for col_id, heading, width in COLUMNS:
            self.tree.heading(col_id, text=heading)
            anchor = "center" if col_id in ("active_cons", "max_connections", "trial") else "w"
            self.tree.column(col_id, width=width, anchor=anchor)
        for cat, (_, fg, bg) in CATEGORY_STYLE.items():
            self.tree.tag_configure(cat, foreground=fg, background=bg)

        vsb = ttk.Scrollbar(res, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # right-click menu to copy
        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Copy selected (user:pass)",
                              command=lambda: self.copy_selected(False))
        self.menu.add_command(label="Copy selected (full line)",
                              command=lambda: self.copy_selected(True))
        self.tree.bind("<Button-3>", self._show_menu)
        self.tree.bind("<Control-c>", lambda e: self.copy_selected(False))

        # stats + export
        bottom = ttk.Frame(main)
        bottom.pack(fill="x", pady=6)
        self.stats_label = ttk.Label(
            bottom, text="Total: 0 | Active: 0 | Expired: 0 | Dead: 0")
        self.stats_label.pack(side="left")
        ttk.Button(bottom, text="Export Active",
                   command=lambda: self.export_results(active_only=True)).pack(
            side="right", padx=4)
        ttk.Button(bottom, text="Export All",
                   command=lambda: self.export_results(active_only=False)).pack(
            side="right", padx=4)

    # ---- helpers ---------------------------------------------------------
    def parse_accounts(self):
        accounts, seen = [], set()
        text = self.accounts_text.get("1.0", tk.END)
        for line in text.splitlines():
            line = line.strip()
            if not line or ":" not in line:
                continue
            username, password = line.split(":", 1)
            username, password = username.strip(), password.strip()
            key = (username, password)
            if username and key not in seen:
                seen.add(key)
                accounts.append(key)
        return accounts

    def _row_values(self, r):
        return (r["username"], r["password"], r["status"], r["expire_date"],
                r["active_cons"], r["max_connections"], r["trial"])

    def _passes_filter(self, result):
        f = self.filter_var.get()
        cat = result["category"]
        if f == "all":
            return True
        if f == "active":
            return cat == "active"
        if f == "expired":
            return cat == "expired"
        if f == "dead":
            return cat in DEAD_CATEGORIES
        return True

    # ---- checking --------------------------------------------------------
    def start_check(self):
        if self.checking:
            return
        server = normalize_server(self.server_var.get())
        if not server:
            messagebox.showwarning("Warning", "Please enter the server URL")
            return
        accounts = self.parse_accounts()
        if not accounts:
            messagebox.showwarning(
                "Warning", "Please enter accounts in username:password format")
            return

        self.checking = True
        self.results = []
        self._reset_counters()
        self.total = len(accounts)
        self.tree.delete(*self.tree.get_children())

        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.progress.config(maximum=self.total, value=0)
        self.status_label.config(text=f"Checking {self.total} accounts...")

        self.executor = ThreadPoolExecutor(max_workers=max(1, self.thread_var.get()))
        for username, password in accounts:
            future = self.executor.submit(check_single_account, server, username, password)
            future.add_done_callback(self.on_result)

    def on_result(self, future):
        if not self.checking:
            return
        try:
            result = future.result()
        except Exception:
            return
        with self.lock:
            self.results.append(result)
            self.checked += 1
            cat = result["category"]
            if cat == "active":
                self.active += 1
            elif cat == "expired":
                self.expired += 1
            else:
                self.dead += 1
        self.root.after(0, self.update_ui, result)

    def update_ui(self, result):
        if self._passes_filter(result):
            self.tree.insert("", tk.END, values=self._row_values(result),
                             tags=(result["category"],))
        self.progress.config(value=self.checked)
        self.stats_label.config(
            text=f"Total: {self.total} | Active: {self.active} | "
                 f"Expired: {self.expired} | Dead: {self.dead}")
        if self.checked >= self.total and self.checking:
            self.checking = False
            self.start_btn.config(state="normal")
            self.stop_btn.config(state="disabled")
            self.status_label.config(text="Done!")

    def stop_check(self):
        self.checking = False
        if self.executor:
            self.executor.shutdown(wait=False, cancel_futures=True)
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.status_label.config(text="Stopped")

    def clear_all(self):
        if self.checking:
            return
        self.results = []
        self._reset_counters()
        self.tree.delete(*self.tree.get_children())
        self.progress.config(value=0)
        self.status_label.config(text="Ready")
        self.stats_label.config(text="Total: 0 | Active: 0 | Expired: 0 | Dead: 0")

    # ---- filter / copy / export -----------------------------------------
    def apply_filter(self):
        self.tree.delete(*self.tree.get_children())
        for r in self.results:
            if self._passes_filter(r):
                self.tree.insert("", tk.END, values=self._row_values(r),
                                 tags=(r["category"],))

    def _show_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            if row not in self.tree.selection():
                self.tree.selection_set(row)
            self.menu.tk_popup(event.x_root, event.y_root)

    def copy_selected(self, full_line):
        selection = self.tree.selection()
        if not selection:
            return
        lines = []
        for item in selection:
            v = self.tree.item(item, "values")
            if full_line:
                lines.append(f"{v[0]}:{v[1]} | {v[2]} | Exp: {v[3]} | "
                             f"Cons: {v[4]}/{v[5]} | Trial: {v[6]}")
            else:
                lines.append(f"{v[0]}:{v[1]}")
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(lines))

    def export_results(self, active_only):
        rows = [r for r in self.results if r["category"] == "active"] if active_only \
            else list(self.results)
        if not rows:
            messagebox.showinfo("Info", "No results to export")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".txt",
            initialfile="active.txt" if active_only else "results.txt",
            filetypes=[("Text file", "*.txt"), ("CSV file", "*.csv")])
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                with open(path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(["username", "password", "status", "expire_date",
                                     "active_cons", "max_connections", "trial"])
                    for r in rows:
                        writer.writerow(self._row_values(r))
            else:
                with open(path, "w", encoding="utf-8") as f:
                    for r in rows:
                        f.write(f"{r['username']}:{r['password']} | {r['status']} | "
                                f"Exp: {r['expire_date']} | "
                                f"Cons: {r['active_cons']}/{r['max_connections']} | "
                                f"Trial: {r['trial']}\n")
            messagebox.showinfo("Success", f"Exported {len(rows)} result(s) to:\n{path}")
        except OSError as exc:
            messagebox.showerror("Error", str(exc))


def main():
    root = tk.Tk()
    MultiCheckApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
