# cliphist

**Discipline: Sprint** (300 lines, standard library only). 273 lines by the official `sprint_count.py`.

## The problem

A laptop clipboard holds one item. Copy a second thing and the first is gone. Phones keep several, desktops do not.
cliphist is a small window that remembers what you copy, so you can pick one or several items and paste them anywhere.
Windows 10 and 11 already have a history on Win+V. cliphist works the same on Windows, macOS and Linux, and adds three
things Win+V does not do: hiding private details before you paste, a local phone bridge, and automatic handling of passwords.

## Run it

Needs Python 3.9 or newer. Nothing to install: it uses `tkinter`, which ships with Python.

    python3 cliphist.py              # on Windows type: python cliphist.py
    python3 cliphist.py --phone      # also turn on the phone bridge (see below)

Linux only: if you see "No module named tkinter", run `sudo apt install python3-tk` first.

Keep the window open, copy things as you normally do, and they appear in the list (newest first).

- **Copy selected** (or double-click, or Enter): puts the chosen item back on the clipboard. Select several (Ctrl-click or
  Shift-click) and they are joined, oldest first, one per line, so you can paste five copied things in one go.
- **Pin / unpin** keeps an item and saves it across restarts. **Delete** and **Clear all** remove items (pinned items stay).
- The search box filters the list as you type.

## Twist 1: Copy hidden (safe paste into AI chats)

Pasting an email thread or a log into an AI chat or a shared channel leaks names, numbers and keys. Select items and press
**Copy hidden**: emails, phone numbers, card numbers (confirmed with the Luhn check), IP addresses, API keys and private key
blocks are swapped for placeholders such as `[EMAIL_1]` and `[CARD_1]`. The same value always gets the same placeholder.

Then paste into the chat, copy the reply, and press **Restore**: every placeholder in the reply turns back into the real value.
The swaps live in memory only. They are never written to disk and are gone when the window closes.

Things that only look private are left alone: dates, short numbers, 16-digit order numbers that fail the card check, and
addresses like 999.1.1.1. Redaction errs on the side of hiding, so a long digit string may sometimes be hidden as a phone number.

## Twist 2: Phone bridge

Run `python3 cliphist.py --phone`. The window shows an address such as `http://192.168.1.20:8765/Qx7...`. Open it on your phone
(same Wi-Fi). You see your laptop's clipboard history with a **Copy** button on each item, and a box to **Send** text the other
way: it lands on your laptop clipboard, ready to paste with Ctrl+V. No cloud, no account, no install on the phone.

It is off unless you ask for it. The random token in the address is the only key, so it only works for someone who has the
address; wrong or missing tokens get a 404, uploads over 100 KB are refused, copied text is escaped so it cannot run as HTML,
and secrets are never shown on the page. The connection is plain HTTP on your own network, so use it on a network you trust.
Windows may ask whether to allow Python through the firewall: allow it on private networks only.

## Passwords never sit in the history

Anything that looks like a password, an AWS key, a GitHub or Slack token or a private key is shown as
`[hidden: looks like a secret]`, left out of search and of the phone page, never saved to disk, and removed after 60 seconds
(and cleared from the clipboard too if it is still there).

## Check every claim

    python -m unittest discover -s tests -v      # 45 tests, one command (use python3 on Mac and Linux)
    python sprint_count.py                       # the official Sprint line counter

The tests cover the history (order, repeats, limits, pins, search, merge, Unicode), secret handling, storage (restart,
damaged and unwritable files), redaction (every kind, same-value placeholders, round trip, things that must not be hidden,
a private key block, regex characters, hostile and huge input such as a 1 MB block of text), the phone bridge over real HTTP
(page, escaping, secrets hidden, wrong tokens, uploads, oversize and malformed requests, busy port), and end-to-end tests in a
real window: copy twice and paste both, hide then restore a reply, and text arriving from the phone.
The window tests need a screen. On a machine without one they are skipped and the other tests still run.

## Decisions

- **Logic apart from the window.** `History`, `Vault` and `start_bridge` have no GUI code, so almost everything is tested without a screen.
- **Polling, not hooks.** Tk has no clipboard-changed event that works everywhere, so the clipboard is read a few times a second.
- **The server never touches the window.** Text from the phone goes into a queue that the window reads, because Tk is not thread-safe.
- **Bounded patterns.** Every redaction pattern has length limits, found by testing: an unbounded email pattern froze on a block of 1,000,000 letters.
- **Secrets and redaction are heuristics.** Both are tested, but neither is perfect.

## Limits, stated plainly

- Text only. Copied images and files are not kept.
- The window must stay open to record. There is no tray icon and no global hotkey, because those need system-specific code.
- On Linux, text copied from this window can vanish when it closes. Keep it open while you paste.
- Detection will miss some secrets (for example a password containing `/`) and may hide a few harmless strings.
- The phone page copies with the browser's standard copy command, which works on common phone browsers but not on every one.

## How AI tools were used

(Fill in at submission: which parts you wrote, which an AI assistant helped with, and how you checked them.)
