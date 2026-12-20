#!/usr/bin/env python3
"""A small, cross-platform clipboard history with private-data protection."""
import hmac
import html
import http.server
import json
import math
import queue
import re
import secrets
import socket
import sys
import threading
import time
import tkinter as tk
import urllib.parse
from pathlib import Path

# Keep limits central so the desktop, storage and phone bridge agree.
MAX_ITEMS, POLL_MS, SECRET_SECONDS, MAX_UPLOAD = 50, 400, 60, 100_000
STORE = Path.home() / ".cliphist.json"
TOKEN_FORMATS = [re.compile(p) for p in (
    r"AKIA[0-9A-Z]{16}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)",
    r"gh[pousr]_[A-Za-z0-9]{36,}", r"xox[baprs]-[A-Za-z0-9-]{10,}",
)]
# Order is intentional: known credentials take priority over general patterns.
PATTERNS = (
    ("SECRET", "|".join(rule.pattern for rule in TOKEN_FORMATS)),
    ("EMAIL", r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,8}"),
    ("CARD", r"\b(?:\d[ -]?){12,18}\d\b"),
    ("IP", r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),
    ("PHONE", r"\+?\d[\d ()-]{7,30}\d"),
)
SENSITIVE = re.compile("|".join(f"(?P<{kind}>{rule})" for kind, rule in PATTERNS))
PLACEHOLDER = re.compile(r"\[(?:SECRET|EMAIL|CARD|IP|PHONE)_\d+\]")
PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>cliphist</title><body style="font:16px sans-serif;margin:12px">
<h3>On your computer's clipboard</h3>__ITEMS__
<h3>Send to your computer</h3>
<form method=post action="/__TOKEN__/send"><textarea name=text style="width:100%;height:6em"></textarea>
<button>Send</button></form>
<script>for (const b of document.querySelectorAll("button.copy")) b.onclick = () => {
 const t=document.createElement("textarea");t.value=b.previousElementSibling.textContent;
 document.body.appendChild(t);t.select();document.execCommand("copy");t.remove();b.textContent="Copied";
};</script>"""


def entropy(value):
    """Measure character variety; random-looking single tokens are often credentials."""
    return -sum((n / len(value)) * math.log2(n / len(value))
                for n in map(value.count, set(value)))


def looks_secret(text):
    """Recognise common tokens and high-entropy strings without flagging normal prose."""
    word = text.strip()
    if any(rule.search(word) for rule in TOKEN_FORMATS):
        return True
    classes = (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\s]")
    variety = sum(bool(re.search(pattern, word)) for pattern in classes)
    has_separators = re.search(r"[\s/\\]", word) or word.startswith(("http", "www"))
    return 8 <= len(word) <= 128 and not has_separators and variety >= 3 and entropy(word) >= 3.3


def luhn(digits):
    """Validate a payment-card check digit to avoid hiding ordinary long numbers."""
    total = 0
    for index, digit in enumerate(reversed(digits)):
        number = int(digit) * (1 + index % 2)
        total += sum(divmod(number, 10))
    return total % 10 == 0


def label(item):
    """Create a safe, short row label; never expose a detected secret."""
    prefix = "* " if item["pinned"] else ""
    if item["secret"]:
        return prefix + "[hidden: looks like a secret]"
    first = item["text"].strip().splitlines()[0]
    return prefix + (first if len(first) <= 70 else first[:67] + "...")


class Vault:
    """Keep reversible redaction mappings in memory only, never in the history file."""
    def __init__(self):
        self.original, self.placeholder, self.counts = {}, {}, {}

    def redact(self, text):
        hits = []

        def replace(match):
            value, kind = match.group(), match.lastgroup
            digits = re.sub(r"\D", "", value)
            if kind == "CARD" and not luhn(digits):
                kind = "PHONE"
            invalid_phone = kind == "PHONE" and not 9 <= len(digits) <= 15
            invalid_ip = kind == "IP" and max(map(int, value.split("."))) > 255
            if invalid_phone or invalid_ip:
                return value
            placeholder = self.placeholder.get(value)
            if placeholder is None:
                self.counts[kind] = self.counts.get(kind, 0) + 1
                placeholder = f"[{kind}_{self.counts[kind]}]"
                self.placeholder[value] = placeholder
                self.original[placeholder] = value
            hits.append(placeholder)
            return placeholder

        return SENSITIVE.sub(replace, text), len(hits)

    def restore(self, text):
        count = sum(token in self.original for token in PLACEHOLDER.findall(text))
        restored = PLACEHOLDER.sub(lambda m: self.original.get(m.group(), m.group()), text)
        return restored, count


class History:
    """Manage newest-first clipboard entries and persist only non-secret text."""
    def __init__(self, store=None, limit=MAX_ITEMS, clock=time.time):
        self.items, self.store, self.limit, self.clock = [], store, limit, clock
        if store and Path(store).exists():
            try:
                saved = json.loads(Path(store).read_text(encoding="utf-8"))
                self.items = [{"text": row["text"], "pinned": bool(row.get("pinned")),
                               "secret": False, "at": clock()} for row in saved]
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.items = []

    def add(self, text):
        if not text.strip():
            return
        item = next((row for row in self.items if row["text"] == text), None)
        if item:
            self.items.remove(item)
        else:
            item = {"text": text, "pinned": False, "secret": looks_secret(text)}
        item["at"] = self.clock()
        self.items.insert(0, item)
        while len(self.items) > self.limit and not all(row["pinned"] for row in self.items):
            self.items.remove(next(row for row in reversed(self.items) if not row["pinned"]))

    def expire(self):
        expired = [row["text"] for row in self.items
                   if row["secret"] and self.clock() - row["at"] > SECRET_SECONDS]
        self.items = [row for row in self.items if row["text"] not in expired]
        return expired

    def visible(self, query=""):
        query = query.lower()
        return [row for row in self.items if not query or
                (not row["secret"] and query in row["text"].lower())]

    def merge(self, picked):
        # The list is newest first; reverse selection order to restore copy chronology.
        return "\n".join(row["text"] for row in sorted(picked, key=self.items.index, reverse=True))

    def toggle_pin(self, picked):
        for row in picked:
            row["pinned"] = not row["pinned"]

    def delete(self, picked):
        self.items = [row for row in self.items if row not in picked]

    def clear(self):
        self.items = [row for row in self.items if row["pinned"]]

    def save(self):
        rows = [{"text": row["text"], "pinned": row["pinned"]}
                for row in self.items if not row["secret"]]
        try:
            if self.store:
                Path(self.store).write_text(json.dumps(rows), encoding="utf-8")
        except OSError:
            pass  # A read-only home directory must not stop clipboard use.


def lan_address():
    """Find the outgoing LAN address without sending a packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class _BridgeServer(http.server.ThreadingHTTPServer):
    # Disabling SO_REUSEADDR makes a busy port fail consistently, including on Windows.
    allow_reuse_address = False
    daemon_threads = True


def start_bridge(history, inbox, host="0.0.0.0", port=8765):
    """Start the optional local web bridge and return its server and unguessable URL token."""
    token = secrets.token_urlsafe(9)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body=b"", where=None):
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if where:
                self.send_header("Location", where)
            self.end_headers()
            self.wfile.write(body)

        def allowed(self, suffix=""):
            expected = f"/{token}{suffix}".encode()
            return hmac.compare_digest(self.path.rstrip("/").encode(), expected)

        def do_GET(self):
            if not self.allowed():
                return self.reply(404)
            recent = [row["text"] for row in list(history.items) if not row["secret"]][:20]
            cards = "".join(
                f'<pre style="white-space:pre-wrap;background:#eee;padding:8px">{html.escape(text)}</pre>'
                f'<button class=copy>Copy</button>' for text in recent)
            page = PAGE.replace("__TOKEN__", token).replace(
                "__ITEMS__", cards or "<p>Nothing copied yet.</p>")
            self.reply(200, page.encode())

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if not self.allowed("/send") or not size.isdigit():
                return self.reply(404)
            if int(size) > MAX_UPLOAD:
                return self.reply(413)
            fields = urllib.parse.parse_qs(self.rfile.read(int(size)).decode("utf-8", "replace"))
            text = fields.get("text", [""])[0]
            if text.strip():
                inbox.put(text)
            self.reply(303, where=f"/{token}")

    server = _BridgeServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, token


class App:
    """Tk window: poll the clipboard and apply user actions on the GUI thread."""
    def __init__(self, root, history, inbox=None):
        self.root, self.history, self.inbox = root, history, inbox
        self.shown, self.last, self.vault = [], None, Vault()
        root.title("Clipboard history")
        root.attributes("-topmost", True)
        root.geometry("480x520")
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.refresh())
        tk.Entry(root, textvariable=self.query).pack(fill="x", padx=6, pady=6)
        self.box = tk.Listbox(root, selectmode="extended", activestyle="none")
        self.box.pack(fill="both", expand=True, padx=6)
        self.status = tk.Label(root, anchor="w", wraplength=460, justify="left",
                               text="Copy something and it appears here.")
        self.status.pack(fill="x", padx=6)
        actions = (("Copy selected", self.copy), ("Copy hidden", self.copy_hidden),
                   ("Restore", self.restore), ("Pin / unpin", self.pin),
                   ("Delete", self.delete), ("Clear all", self.clear))
        for start in (0, 3):
            bar = tk.Frame(root)
            bar.pack(fill="x", padx=6, pady=2)
            for text, action in actions[start:start + 3]:
                tk.Button(bar, text=text, command=action).pack(side="left", expand=True, fill="x")
        self.box.bind("<Double-Button-1>", lambda event: self.copy())
        root.bind("<Return>", lambda event: self.copy())
        root.bind("<Delete>", lambda event: self.delete())
        self.refresh()
        self.poll()

    def picked(self):
        return [self.shown[index] for index in self.box.curselection()]

    def say(self, text):
        self.status.config(text=text)

    def refresh(self):
        self.shown = self.history.visible(self.query.get())
        self.box.delete(0, "end")
        for row in self.shown:
            self.box.insert("end", label(row))
        self.history.save()

    def put_on_clipboard(self, text):
        self.last = text  # Prevent the next poll from adding our own paste as a new copy.
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()

    def poll(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            text = None
        if text and text != self.last:
            self.last = text
            self.history.add(text)
            self.refresh()
        while self.inbox is not None and not self.inbox.empty():
            self.history.add(self.inbox.get_nowait())
            self.put_on_clipboard(self.history.items[0]["text"])
            self.say("Received text from your phone. It is on the clipboard: paste it with Ctrl+V.")
            self.refresh()
        expired = self.history.expire()
        if expired:
            if self.last in expired:
                self.root.clipboard_clear()
                self.last = None
            self.refresh()
        self.root.after(POLL_MS, self.poll)

    def copy(self):
        picked = self.picked()
        if picked:
            self.put_on_clipboard(self.history.merge(picked))
            self.say(f"Copied {len(picked)} item(s). Paste with Ctrl+V.")

    def copy_hidden(self):
        picked = self.picked()
        if picked:
            text, count = self.vault.redact(self.history.merge(picked))
            self.put_on_clipboard(text)
            self.say(f"Copied with {count} private value(s) hidden. Paste it, then copy the reply and press Restore.")

    def restore(self):
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return self.say("Nothing to restore: the clipboard is empty.")
        restored, count = self.vault.restore(text)
        self.put_on_clipboard(restored)
        self.say(f"Restored {count} value(s). Paste with Ctrl+V.")

    def pin(self):
        self.history.toggle_pin(self.picked())
        self.refresh()

    def delete(self):
        self.history.delete(self.picked())
        self.refresh()

    def clear(self):
        self.history.clear()
        self.refresh()


def main():
    root, inbox = tk.Tk(), queue.Queue()
    app = App(root, History(STORE), inbox)
    if "--phone" in sys.argv:
        try:
            _, token = start_bridge(app.history, inbox)
            app.say(f"Phone bridge: open http://{lan_address()}:8765/{token} on your phone (same Wi-Fi).")
            print(app.status.cget("text"), flush=True)
        except OSError as error:
            app.say(f"The phone bridge could not start: {error}")
    root.mainloop()


if __name__ == "__main__":
    main()
