# Run all tests with one command, from the project folder:  python -m unittest discover -s tests -v
import http.client
import json
import queue
import sys
import tempfile
import tkinter as tk
import time
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cliphist

# Fake secrets are built from pieces so that no key-like text sits in the repository.
FAKE_AWS = "AKIA" + "IOSFODNN7EXAMPLE"
FAKE_GITHUB = "ghp_" + "a" * 36
PASSWORD = "k8$Pq2!vLm9#xZ"
VISA = "4111 1111 " + "1111 1111"  # the standard test card number


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def texts(history):
    return [i["text"] for i in history.items]


class TestHistory(unittest.TestCase):
    def test_copying_twice_keeps_both_newest_first(self):
        h = cliphist.History()
        h.add("first")
        h.add("second")
        self.assertEqual(texts(h), ["second", "first"])

    def test_copying_the_same_thing_again_moves_it_to_the_top(self):
        h = cliphist.History()
        for text in ("a", "b", "a"):
            h.add(text)
        self.assertEqual(texts(h), ["a", "b"])

    def test_blank_and_whitespace_only_text_is_ignored(self):
        h = cliphist.History()
        for text in ("", "   ", "\n\t"):
            h.add(text)
        self.assertEqual(h.items, [])

    def test_limit_drops_the_oldest_but_never_a_pinned_item(self):
        h = cliphist.History(limit=3)
        for text in ("a", "b", "c"):
            h.add(text)
        h.toggle_pin([h.items[-1]])  # pin "a", the oldest
        h.add("d")
        h.add("e")
        self.assertEqual(texts(h), ["e", "d", "a"])

    def test_everything_pinned_never_loops_forever(self):
        h = cliphist.History(limit=1)
        h.add("a")
        h.toggle_pin(h.items)
        h.add("b")
        h.toggle_pin(h.items[:1])
        h.add("c")
        self.assertIn("c", texts(h))

    def test_search_is_case_insensitive(self):
        h = cliphist.History()
        h.add("Hello World")
        h.add("something else")
        self.assertEqual([i["text"] for i in h.visible("hello")], ["Hello World"])

    def test_merge_joins_oldest_first_like_the_copy_order(self):
        h = cliphist.History()
        for text in ("one", "two", "three"):
            h.add(text)
        self.assertEqual(h.merge(h.items), "one\ntwo\nthree")
        self.assertEqual(h.merge([h.items[0]]), "three")

    def test_delete_and_clear_keep_pinned_items(self):
        h = cliphist.History()
        for text in ("a", "b", "c"):
            h.add(text)
        h.toggle_pin([h.items[2]])
        h.delete([h.items[0]])
        self.assertEqual(texts(h), ["b", "a"])
        h.clear()
        self.assertEqual(texts(h), ["a"])

    def test_multiline_and_unicode_text_survive(self):
        h = cliphist.History()
        h.add("line one\nline two ✓ ñ")
        self.assertEqual(h.merge(h.items), "line one\nline two ✓ ñ")
        self.assertEqual(cliphist.label(h.items[0]), "line one")


class TestSecrets(unittest.TestCase):
    def test_secrets_are_recognised(self):
        for text in (FAKE_AWS, FAKE_GITHUB, PASSWORD, "-----BEGIN RSA PRIVATE KEY-----\nabc"):
            self.assertTrue(cliphist.looks_secret(text), text)

    def test_ordinary_text_is_not_a_secret(self):
        for text in ("hello world", "https://example.com/a1B2c3", "Hello123!", "john.smith@example.com",
                     "C:\\Users\\Foo1", "Meeting at 10:30 in room 4B", "short", "x" * 200):
            self.assertFalse(cliphist.looks_secret(text), text)

    def test_secrets_are_hidden_unsearchable_and_never_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "history.json"
            h = cliphist.History(store)
            h.add(PASSWORD)
            h.add("plain note")
            h.save()
            self.assertEqual(cliphist.label(h.items[1]), "[hidden: looks like a secret]")
            self.assertEqual([i["text"] for i in h.visible("k8")], [])
            self.assertNotIn(PASSWORD, store.read_text())
            self.assertEqual(texts(cliphist.History(store)), ["plain note"])

    def test_secrets_expire_after_a_minute(self):
        clock = Clock()
        h = cliphist.History(clock=clock)
        h.add(PASSWORD)
        h.add("plain note")
        clock.now += 59
        self.assertEqual(h.expire(), [])
        clock.now += 2
        self.assertEqual(h.expire(), [PASSWORD])
        self.assertEqual(texts(h), ["plain note"])


class TestStorage(unittest.TestCase):
    def test_pins_and_items_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "history.json"
            h = cliphist.History(store)
            h.add("keep me")
            h.add("other")
            h.toggle_pin([h.items[1]])
            h.save()
            again = cliphist.History(store)
            self.assertEqual(texts(again), ["other", "keep me"])
            self.assertEqual([i["pinned"] for i in again.items], [False, True])

    def test_damaged_or_odd_store_files_do_not_stop_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "history.json"
            for content in ("{not json", "[1, 2]", '{"a": 1}', "null", "", json.dumps([{"nope": 1}])):
                store.write_text(content)
                self.assertEqual(cliphist.History(store).items, [], content)

    def test_unwritable_store_does_not_crash(self):
        h = cliphist.History(store="/nonexistent-folder/history.json")
        h.add("a")
        h.save()
        self.assertEqual(texts(h), ["a"])


class TestRedaction(unittest.TestCase):
    def setUp(self):
        self.vault = cliphist.Vault()

    def test_luhn(self):
        self.assertTrue(cliphist.luhn("4111111111111111"))
        self.assertFalse(cliphist.luhn("4111111111111112"))

    def test_each_kind_of_private_detail_is_hidden(self):
        text = f"mail bob@example.com or call +234 801 234 5678, card {VISA}, server 192.168.1.10, key {FAKE_AWS}"
        hidden, count = self.vault.redact(text)
        self.assertEqual(count, 5)
        for real in ("bob@example.com", "+234 801 234 5678", VISA, "192.168.1.10", FAKE_AWS):
            self.assertNotIn(real, hidden)
        for kind in ("EMAIL", "PHONE", "CARD", "IP", "SECRET"):
            self.assertIn(f"[{kind}_1]", hidden)

    def test_the_same_value_gets_the_same_placeholder_and_new_values_get_new_numbers(self):
        hidden, count = self.vault.redact("a@x.com then b@x.com then a@x.com")
        self.assertEqual(hidden, "[EMAIL_1] then [EMAIL_2] then [EMAIL_1]")
        self.assertEqual(count, 3)

    def test_things_that_only_look_like_private_data_are_left_alone(self):
        for text in ("2026-12-18", "order 1234567890123456", "version 999.1.1.1", "room 4B at 10:30",
                     "plain words only", "", "   ", "12345", "4111 1111 1111 1112 is not a card"[:0] + "x"):
            hidden, count = self.vault.redact(text)
            self.assertEqual((hidden, count), (text, 0), text)

    def test_a_number_that_fails_the_card_check_is_a_phone_number_only_if_phone_sized(self):
        not_a_card = next(n for n in range(4111111111110, 4111111111130) if not cliphist.luhn(str(n)))  # 13 digits
        self.assertEqual(self.vault.redact(f"call {not_a_card}"), ("call [PHONE_1]", 1))
        sixteen_digits = "4111 1111 1111 1112"
        self.assertFalse(cliphist.luhn(sixteen_digits.replace(" ", "")))
        self.assertEqual(self.vault.redact(f"order {sixteen_digits}"), (f"order {sixteen_digits}", 0))

    def test_a_private_key_block_is_hidden_whole(self):
        block = "-----BEGIN RSA PRIVATE KEY-----\nabc\ndef\n-----END RSA PRIVATE KEY-----"
        hidden, _ = self.vault.redact(f"before\n{block}\nafter")
        self.assertEqual(hidden, "before\n[SECRET_1]\nafter")

    def test_restore_undoes_redact_exactly(self):
        samples = [f"mail bob@example.com card {VISA} ip 10.0.0.1 token {FAKE_GITHUB}.", "no private data here",
                   "line one\n+1 (555) 123-4567\nline three ✓", "bob@example.com " * 5]
        for sample in samples:
            hidden, _ = self.vault.redact(sample)
            self.assertEqual(self.vault.restore(hidden)[0], sample)

    def test_restore_works_inside_a_reply_and_ignores_unknown_placeholders(self):
        self.vault.redact("write to bob@example.com")
        text, count = self.vault.restore("Dear [EMAIL_1], also [EMAIL_9] and [CARD_3].")
        self.assertEqual(text, "Dear bob@example.com, also [EMAIL_9] and [CARD_3].")
        self.assertEqual(count, 1)

    def test_restore_does_not_misread_regex_characters_in_values(self):
        self.vault.original["[EMAIL_1]"] = "a\\1\\g<0>$&b"  # backslashes and group references must stay literal
        self.assertEqual(self.vault.restore("x [EMAIL_1] y")[0], "x a\\1\\g<0>$&b y")

    def test_a_new_vault_knows_nothing(self):
        self.vault.redact("bob@example.com")
        self.assertEqual(cliphist.Vault().restore("[EMAIL_1]"), ("[EMAIL_1]", 0))

    def test_huge_and_hostile_input_finishes_quickly(self):
        start = time.time()
        for text in ("1 " * 100_000, "9" * 200_000, "a" * 1_000_000, "-----BEGIN PRIVATE KEY-----" * 2000, "@" * 50_000):
            self.vault.redact(text)
        self.assertLess(time.time() - start, 10)


class TestBridge(unittest.TestCase):
    def setUp(self):
        self.history, self.inbox = cliphist.History(), queue.Queue()
        self.server, self.token = cliphist.start_bridge(self.history, self.inbox, host="127.0.0.1", port=0)
        self.port = self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def ask(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        return response.status, response.read().decode(), response.getheader("Location")

    def send(self, text, path=None):
        body = ("text=" + urllib.parse.quote(text)).encode()
        return self.ask("POST", path or f"/{self.token}/send", body,
                        {"Content-Type": "application/x-www-form-urlencoded"})

    def test_the_page_lists_history_newest_first(self):
        self.history.add("older note")
        self.history.add("newer note")
        status, page, _ = self.ask("GET", f"/{self.token}")
        self.assertEqual(status, 200)
        self.assertLess(page.index("newer note"), page.index("older note"))
        self.assertEqual(self.ask("GET", f"/{self.token}/")[0], 200)

    def test_html_in_copied_text_cannot_run_on_the_phone(self):
        self.history.add("<script>alert(1)</script>")
        _, page, _ = self.ask("GET", f"/{self.token}")
        self.assertNotIn("<script>alert(1)", page)
        self.assertIn("&lt;script&gt;alert(1)", page)

    def test_secrets_are_never_shown_on_the_phone(self):
        self.history.add(PASSWORD)
        self.history.add(FAKE_GITHUB)
        _, page, _ = self.ask("GET", f"/{self.token}")
        self.assertNotIn(PASSWORD, page)
        self.assertNotIn(FAKE_GITHUB, page)

    def test_without_the_right_token_nothing_is_served_or_accepted(self):
        self.history.add("private note")
        for path in ("/", "/wrong", f"/{self.token}x", "/" + self.token[:-1], f"/{self.token}/other", ""):
            self.assertEqual(self.ask("GET", path or "/")[0], 404, path)
        self.assertEqual(self.send("sneaky", "/wrong/send")[0], 404)
        self.assertTrue(self.inbox.empty())

    def test_text_sent_from_the_phone_reaches_the_inbox(self):
        status, _, where = self.send("hello from the phone ✓ café\nsecond line")
        self.assertEqual((status, where), (303, f"/{self.token}"))
        self.assertEqual(self.inbox.get_nowait(), "hello from the phone ✓ café\nsecond line")

    def test_blank_text_is_not_queued(self):
        self.send("   ")
        self.send("")
        self.assertTrue(self.inbox.empty())

    def test_oversized_or_malformed_uploads_are_refused(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", f"/{self.token}/send")
        connection.putheader("Content-Length", str(cliphist.MAX_UPLOAD + 1))
        connection.endheaders()
        self.assertEqual(connection.getresponse().status, 413)
        self.assertEqual(self.ask("POST", f"/{self.token}/send", b"x", {"Content-Length": "abc"})[0], 404)
        self.assertTrue(self.inbox.empty())

    def test_an_empty_history_still_gives_a_page(self):
        status, page, _ = self.ask("GET", f"/{self.token}")
        self.assertEqual(status, 200)
        self.assertIn("Nothing copied yet", page)

    def test_two_bridges_have_different_tokens(self):
        other, token = cliphist.start_bridge(self.history, self.inbox, host="127.0.0.1", port=0)
        other.shutdown()
        other.server_close()
        self.assertNotEqual(token, self.token)

    def test_a_busy_port_is_reported_not_hidden(self):
        with self.assertRaises(OSError):
            cliphist.start_bridge(self.history, self.inbox, host="127.0.0.1", port=self.port)

    def test_lan_address_is_an_ip_address(self):
        self.assertRegex(cliphist.lan_address(), r"^\d+\.\d+\.\d+\.\d+$")


class TestWindow(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError:
            self.skipTest("no display available for the window test")
        self.root.withdraw()
        self.root.clipboard_clear()  # the app reads the clipboard on start, so begin every test from empty

    def tearDown(self):
        for job in self.root.tk.splitlist(self.root.tk.call("after", "info")):
            self.root.after_cancel(job)  # a timer left behind would fire inside the next test's window
        self.root.destroy()

    def test_copy_twice_then_paste_both(self):
        # The whole point of the tool, end to end through a real window and the real clipboard.
        app = cliphist.App(self.root, cliphist.History())
        for text in ("first thing", "second thing"):
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.root.update()
            app.poll()
        self.assertEqual(texts(app.history), ["second thing", "first thing"])
        self.assertEqual(app.box.size(), 2)
        app.box.selection_set(0, "end")
        app.copy()
        self.assertEqual(self.root.clipboard_get(), "first thing\nsecond thing")
        app.poll()
        self.assertEqual(len(app.history.items), 2)  # pasting a merge does not add clutter to the history

    def test_empty_clipboard_does_not_break_polling(self):
        with mock.patch.object(self.root, "clipboard_get", side_effect=tk.TclError("empty")):
            app = cliphist.App(self.root, cliphist.History())  # Tk raises TclError when empty or not text
            app.poll()
        self.assertEqual(app.history.items, [])

    def test_a_copied_secret_is_taken_off_the_clipboard_when_it_expires(self):
        clock = Clock()
        app = cliphist.App(self.root, cliphist.History(clock=clock))
        self.root.clipboard_clear()
        self.root.clipboard_append(PASSWORD)
        self.root.update()
        app.poll()
        self.assertEqual(app.box.get(0), "[hidden: looks like a secret]")
        clock.now += 61
        app.poll()
        with self.assertRaises(tk.TclError):
            self.root.clipboard_get()

    def test_copy_hidden_then_restore_the_reply(self):
        # Hide details before pasting into a chat, then restore them in the chat's reply.
        app = cliphist.App(self.root, cliphist.History())
        app.history.add("Email bob@example.com about card " + VISA)
        app.refresh()
        app.box.selection_set(0)
        app.copy_hidden()
        self.assertEqual(self.root.clipboard_get(), "Email [EMAIL_1] about card [CARD_1]")
        self.root.clipboard_clear()
        self.root.clipboard_append("Sure, I wrote to [EMAIL_1] regarding [CARD_1].")
        self.root.update()
        app.restore()
        self.assertEqual(self.root.clipboard_get(), "Sure, I wrote to bob@example.com regarding " + VISA + ".")

    def test_restore_with_an_empty_clipboard_is_reported(self):
        with mock.patch.object(self.root, "clipboard_get", side_effect=tk.TclError("empty")):
            app = cliphist.App(self.root, cliphist.History())
            app.restore()
        self.assertIn("Nothing to restore", app.status.cget("text"))

    def test_text_from_the_phone_lands_on_the_clipboard_and_in_the_history(self):
        inbox = queue.Queue()
        app = cliphist.App(self.root, cliphist.History(), inbox)
        inbox.put("typed on the phone")
        app.poll()
        self.assertEqual(self.root.clipboard_get(), "typed on the phone")
        self.assertEqual(texts(app.history), ["typed on the phone"])
        app.poll()
        self.assertEqual(len(app.history.items), 1)  # and it is not added a second time

    def test_phone_text_and_the_live_bridge_work_together(self):
        inbox = queue.Queue()
        app = cliphist.App(self.root, cliphist.History(), inbox)
        server, token = cliphist.start_bridge(app.history, inbox, host="127.0.0.1", port=0)
        try:
            app.history.add("shown on the phone")
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            connection.request("GET", f"/{token}")
            self.assertIn("shown on the phone", connection.getresponse().read().decode())
            connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            connection.request("POST", f"/{token}/send", b"text=from+the+phone",
                               {"Content-Type": "application/x-www-form-urlencoded"})
            connection.getresponse().read()
            app.poll()
            self.assertEqual(self.root.clipboard_get(), "from the phone")
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
