# cliphist

**Discipline: Sprint**  
**Language:** Python 3.9+  
**Dependencies:** Python standard library only  
**Sprint limit:** 300 counted lines  
**Current count:** 294 lines, measured by the official `sprint_count.py`

## The problem

A laptop clipboard normally holds one item at a time. Copy something new and the previous item is gone. Phones make it easy to keep several copied items, but desktop clipboard workflows are often more limited.

Windows 10 and 11 provide clipboard history through `Win + V`, but that feature is not available in the same way across operating systems. It also does not provide a built-in way to hide private information before sharing copied text or move clipboard content between a computer and a phone.

**cliphist** is a lightweight desktop clipboard manager that keeps a searchable history of copied text. It works across Windows, macOS and Linux, and adds three capabilities:

- **Private-data protection:** Detects common sensitive information and lets users replace it with reversible placeholders before sharing text.
- **Password and token handling:** Recognises likely credentials, hides them from the history display and prevents them from being saved.
- **Local phone bridge:** Lets a phone on the same Wi-Fi network view recent clipboard entries and send text back to the computer.
<img width="709" height="820" alt="image" src="https://github.com/user-attachments/assets/2f52c8af-a362-4479-b921-43847791b6da" />

The application is designed to work without a cloud account, external service or third-party Python package.

## Running cliphist

### Requirements

- Python 3.9 or newer.
- `tkinter`, which provides the desktop interface.
- A desktop environment capable of displaying a Tk window.

No third-party packages need to be installed.

### Start the application (Preferably, use GitBash)

On Windows:

```bash
python cliphist.py
```

On macOS and Linux:

```bash
python3 cliphist.py
```

On some Linux distributions, `tkinter` is packaged separately. If Python reports `No module named tkinter`, install it with:

```bash
sudo apt install python3-tk
```

Once the window is open, copy text normally. cliphist checks the system clipboard periodically and adds new text to the history, with the newest entry at the top.

### Clipboard history controls

- **Copy selected:** Copies the selected entry back to the system clipboard.
- **Double-click or Enter:** Copies the selected entry.
- **Multiple selections:** Select several entries with Ctrl-click or Shift-click. They are joined with newline characters in their original copy order, so they can be pasted together.
- **Pin / unpin:** Keeps important entries in the history and preserves them across restarts.
- **Delete:** Removes the selected entries.
- **Clear all:** Removes unpinned entries while retaining pinned ones.
- **Search:** Filters the history as text is entered. Detected secrets are excluded from search results.

The history is limited to 50 entries. When the limit is reached, the oldest unpinned entry is removed first. Pinned entries are retained.
<img width="709" height="88" alt="image" src="https://github.com/user-attachments/assets/d601a94a-b733-405a-92b2-a10773d5d306" />


## Private-data protection: Copy hidden and Restore

Sharing copied text with an AI assistant, a colleague or a public channel can expose information that was never intended to leave its original context. An email thread, for example, may contain addresses, phone numbers, payment details or API credentials.

cliphist provides a reversible redaction workflow for this problem.

### 1. Copy hidden

Select one or more history entries and click **Copy hidden**.

The application checks the selected text for:

- Email addresses.
- Phone numbers.
- Payment-card-like numbers, with a Luhn checksum check.
- IPv4 addresses.
- Recognised API keys, access tokens and private-key blocks.

Matching values are replaced with placeholders such as:

```text
[EMAIL_1]
[CARD_1]
[SECRET_1]
```

Repeated occurrences of the same value receive the same placeholder. Different values receive different numbered placeholders within their category.

The resulting text is placed on the clipboard, ready to paste into another application.
<img width="712" height="172" alt="image" src="https://github.com/user-attachments/assets/aff61740-8dd8-448b-a868-4e0039d6469e" />


### 2. Restore

After sharing the redacted text, copy the response back to the clipboard and click **Restore**.

cliphist replaces recognised placeholders with their original values. This allows a response containing placeholders to be restored without manually looking up and replacing each value.

The original-value mappings are kept in memory by the `Vault` class. They are not written to the history file and are lost when the application closes.

### Detection limitations

Redaction uses pattern matching and heuristics, not a perfect understanding of context.

For example, a long number that fails the card checksum may still be treated as a phone number if it matches the phone-number pattern. Some harmless text may therefore be hidden, while some sensitive values may not be detected.

Always review redacted text before sharing it. Do not treat automatic detection as a guarantee that all private information has been removed.

## Automatic handling of passwords and secrets

Some copied values should not remain in clipboard history at all.

cliphist checks copied text for recognised credential formats, including:

- AWS access keys.
- GitHub tokens.
- Slack tokens.
- Private-key blocks.
- Other random-looking strings that meet the application's high-entropy heuristic.

Detected secrets are represented in the desktop list as:

```text
[hidden: looks like a secret]
```
<img width="319" height="115" alt="image" src="https://github.com/user-attachments/assets/0eadcb2c-d63b-4c0a-a678-c3c475c14f64" />


Their actual values are excluded from search results, excluded from persistent storage and never included on the phone bridge page.

Secret entries expire after 60 seconds. If an expiring secret is still the current clipboard content, cliphist also clears the clipboard.

This detection is heuristic. It can miss unusual credentials and may occasionally classify a harmless random-looking string as a secret.

## Phone bridge

cliphist can share clipboard history with a phone on the same local Wi-Fi network.

Start the application with:

On Windows:

```bash
python cliphist.py --phone
```

On macOS and Linux:

```bash
python3 cliphist.py --phone
```

The application starts its normal desktop window and an optional local HTTP server on port `8765`. It displays an address containing the computer's local network IP address and a randomly generated access token.

Open that address in a browser on your phone.

### What the phone page can do

The page provides two functions:

1. **Receive from the computer:** View up to the 20 most recent non-secret clipboard entries and copy an individual entry using its Copy button.
2. **Send to the computer:** Enter text in the form and submit it. The text is passed to the desktop application, added to clipboard history and placed on the computer's clipboard, ready to paste.

No mobile application, account or cloud service is required.

### Security and network behaviour

The bridge is disabled unless `--phone` is supplied.

Access to the page requires the randomly generated token in its URL. Requests with an incorrect or missing token receive a 404 response. The server also uses constant-time token comparison.

Additional protections include:

- Text displayed on the phone page is HTML-escaped to prevent copied content from being interpreted as executable markup.
- Detected secrets are excluded from the page.
- Uploads larger than 100,000 bytes are rejected.
- Text received from the phone is passed to a queue. The desktop window processes that queue on its own GUI thread rather than allowing the HTTP server thread to manipulate Tkinter directly.

The bridge uses plain HTTP, not HTTPS. Its token protects access to the page, but traffic is not encrypted. Use it only on a network you trust and do not share the tokenised address with other people.

On Windows, the firewall may ask whether Python should be allowed to accept connections. Allow access on private networks only.

## Where clipboard history is stored

The application stores persistent history in:

```text
~/.cliphist.json
```

This is inside the current user's home directory.

The stored entries include their text and pin status. Detected secrets are excluded before data is written.

If the storage file is damaged or contains unexpected data, cliphist starts with an empty history rather than stopping the application. If the storage location cannot be written to, clipboard use can continue without persistence.

Pinned entries survive normal restarts because they are saved with the rest of the non-secret history.

## Engineering decisions

### Separate history logic from the interface

The `History` and `Vault` classes handle clipboard history and reversible redaction independently of the Tkinter window. The phone bridge is also implemented separately through `start_bridge`.

This separation makes it possible to test most of the application's behaviour without opening a desktop window.

### Polling instead of platform-specific clipboard hooks

Clipboard-change notifications are not consistently available across the supported desktop environments through Tkinter.

cliphist therefore polls the clipboard every 400 milliseconds. This keeps the implementation portable and avoids relying on operating-system-specific hooks.

### Keep Tkinter operations on the GUI thread

Tkinter is not thread-safe. The HTTP server runs separately so it can respond to phone requests without blocking the desktop interface.

When text arrives from the phone, the server places it in a thread-safe queue. The desktop application's polling loop reads that queue and performs clipboard and interface operations on the GUI thread.

### Bound pattern matching

Sensitive-data patterns need to handle long and potentially hostile input without making the application unresponsive.

The redaction patterns use bounded lengths where appropriate. Tests include very large input, including a one-million-character block, to check that matching completes in a reasonable time.

### Keep temporary redaction mappings out of storage

The `Vault` holds original values and their placeholders in memory only. This makes restoration possible during the current session without writing the original private values to the persistent history file.

### Treat detection as a heuristic

Credential detection and redaction cannot identify every possible sensitive value. The implementation combines known token formats, pattern matching, a Luhn check for card-like numbers and an entropy-based heuristic.

The tests cover both values that should be detected and examples that should remain unchanged.

## Known limitations

- **Text only:** Clipboard images and files are not stored.
- **Application must remain open:** Clipboard monitoring stops when the window closes.
- **No global hotkey or system tray:** These would require additional platform-specific handling.
- **Linux clipboard behaviour:** Depending on the desktop environment, text copied from the application may no longer be available after it closes. Keep cliphist open while using copied content.
- **Detection is not perfect:** Some credentials may be missed, and harmless text may occasionally be classified as sensitive.
- **Local HTTP only:** The phone bridge does not encrypt network traffic.
- **Browser compatibility:** The phone page uses the browser's standard copy mechanism. It works on common mobile browsers, but behaviour may vary.

## Testing

Run the complete test suite from the project directory:

```bash
python -m unittest discover -s tests -v
```

On macOS and Linux, use `python3` if that is the command for your Python installation.

The test suite contains 45 tests covering:

- **Clipboard history:** Ordering, repeated copies, limits, pinning, deletion, clearing, searching, merging and Unicode text.
- **Secret handling:** Recognised credentials, hidden values, exclusion from search and storage, and expiration.
- **Storage:** Persistence across restarts, damaged files and unwritable locations.
- **Redaction:** Sensitive-value detection, Luhn validation, consistent placeholders, restoration, invalid values, regex characters and large or hostile input.
- **Phone bridge:** HTTP page delivery, HTML escaping, token validation, secret exclusion, uploads and busy-port handling.
- **Desktop integration:** Clipboard copying, restoration, secret expiration and text received from the phone.

The desktop integration tests require a working graphical display. On systems without one, those tests may be skipped while the remaining tests run.

### Sprint line counter

Run the supplied official counter:

```bash
python sprint_count.py
```
Current verified result:

```text
294  cliphist.py
294  TOTAL of 300: inside the limit
```

The implementation is within the Sprint limit, with six counted lines remaining.

## How AI tools were used

AI assistance was used during development to help rewrite and review the implementation, explain technical decisions, and prepare the documentation.

The resulting implementation was checked against the supplied test suite. The full suite was run on Windows, where all 45 tests passed. The official Sprint counter was also run to verify that the implementation remained within the 300-line limit.

## Built for Code Olympics Winter Championship 2026
cliphist was built for the Sprint discipline during the 72-hour competition window.

The goal was to build a useful, working tool within a strict implementation budget, understand the systems it depends on and make every counted line earn its place.

Team: ENYI HANNAH 
Repository: [https://github.com/Annah12/cliphist](https://github.com/Annah12/cliphist)
Demonstration: [![Watch the DEMO]([https://youtu.be/LRp5rX3JNmE])](https://youtu.be/LRp5rX3JNmE)
