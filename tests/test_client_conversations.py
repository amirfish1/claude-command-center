"""Client conversations data: adapters, clustering, outcomes and caching.

All fixtures are synthetic: an eve session export, an eve request log, an
intake SQLite store and a WatchTower store, built in a temp directory.
"""
import json
import os
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ccc_server import client_conversations as cc

ROOT = Path(__file__).resolve().parent.parent
T0 = 1_800_000_000.0  # fixed epoch for fixtures


def iso(ts):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace("+00:00", "Z")


def write_eve(d, sid="11111111-2222-3333-4444-555555555555", run="wrun_TEST1"):
    lines = [{"type": "eve_session_meta", "session_id": sid, "eve_session_id": run,
              "name": "Helper · Example Bakery", "model": "proxy/test-reception-1",
              "tenant": "example-bakery", "chat": "chat-eve"}]

    def user(ts, text):
        lines.append({"type": "user", "timestamp": iso(ts),
                      "message": {"role": "user", "content": [{"type": "text", "text": text}]}})

    def bot(ts, text):
        lines.append({"type": "assistant", "timestamp": iso(ts),
                      "message": {"role": "assistant", "model": "proxy/test-reception-1",
                                  "content": [{"type": "text", "text": text}]}})
    user(T0, "[Context, not visible to the chat: intro]")
    user(T0 + 10, "Pat: please add holiday hours")
    bot(T0 + 20, "On it")
    user(T0 + 60, "Teammate: internal aside")
    user(T0 + 120, "Pat: closed Dec 24-26")
    user(T0 + 125, "Pat: [Reaction: x to y]")
    bot(T0 + 130, "Added")
    # Three hours later: a separate conversation with no ticket.
    user(T0 + 3 * 3600, "Pat: thanks!")
    bot(T0 + 3 * 3600 + 5, "Anytime")
    p = Path(d) / "eve-sessions"
    p.mkdir(exist_ok=True)
    (p / f"{sid}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n")
    req = Path(d) / "requests.jsonl"
    req.write_text(json.dumps({"id": "REQ-1", "idempotencyKey": f"{run}:turn_1:Holiday hours",
                               "title": "Add holiday hours banner", "ticketRef": "SITE-TEST-1",
                               "createdAt": iso(T0 + 25)}) + "\n")
    return p, req


def write_intake(d):
    path = Path(d) / "intake.sqlite3"
    con = sqlite3.connect(path)
    con.executescript("""
    create table conversation_events (event_id text, client_id text, case_id text, direction text,
      channel text, chat_id text, sender_id text, message_id text, body_hash text, body_excerpt text,
      media_fingerprints_json text, route_decision text, created_at real);
    create table route_decisions (message_key text, action text, case_id text, ref text);
    create table cases (case_id text, primary_ref text, status text, subject text, closed_at real);
    create table llm_usage_receipts (client_id text, model text, recorded_at real);
    """)
    ev = [
        ("e1", "c1", "case_a", "inbound", "customer_group", "chat-1", "s", "m1", "h1", "Fix the schedule page", None, T0),
        ("e2", "c1", None, "outbound", "customer_group", "chat-1", "bot", "", "h2", "Got it", None, T0 + 30),
        ("e3", "c1", None, "inbound", "customer_group", "chat-1", "bot", "m2", "h2", "Got it", None, T0 + 31),
        ("e4", "c1", None, "inbound", "customer_group", "chat-1", "s", "m3", "h3", "[Reaction: x to y]", None, T0 + 40),
        # 20 minutes later but a new topic: split when topic_split is on.
        ("e5", "c1", "case_b", "inbound", "customer_group", "chat-1", "s", "m4", "h4", "Also new flyer", None, T0 + 1200),
        ("e6", "c1", None, "inbound", "private_approver", "chat-2", "o", "m5", "h5", "owner note", None, T0 + 50),
    ]
    con.executemany("insert into conversation_events values (?,?,?,?,?,?,?,?,?,?,'[]',?,?)",
                    [e[:10] + e[10:] for e in ev])
    con.executemany("insert into route_decisions values (?,?,?,?)", [
        ("id:m1", "new_case", "case_a", "TEST-7:fix-schedule"),
        ("id:m4", "new_case", "case_b", "TEST-8:flyer")])
    con.executemany("insert into cases values (?,?,?,?,?)", [
        ("case_a", "TEST-7:fix-schedule", "closed", "Schedule page fix", T0 + 900),
        ("case_b", "TEST-8:flyer", "warm", "New flyer", None)])
    con.execute("insert into llm_usage_receipts values ('c1-prod', 'test-router-1', ?)", (T0 + 25,))
    con.commit()
    con.close()
    return path


def write_wt(d):
    path = Path(d) / "queues.db"
    con = sqlite3.connect(path)
    con.execute("create table items (number integer primary key, project text, ref text, status text,"
                " updated_at text, item_json text, closed_ts real)")

    def item(n, ref, status, summary, closed_ts, model="test-worker-1", **res):
        body = {"ref": ref, "title": ref + " title",
                "resolution": dict(summary=summary, engine="codex", **res),
                "token_usage": {"attempts": [{"role": "worker", "engine": "codex",
                                               "models": [{"model": model}]}]}}
        con.execute("insert into items values (?,?,?,?,?,?,?)",
                    (n, ref.split("-")[0], ref, status, "", json.dumps(body), closed_ts))
    item(1, "SITE-TEST-1", "closed", "Added the banner.", T0 + 600)
    item(2, "TEST-7", "closed", "Fixed it.", T0 + 900)
    item(3, "TEST-8", "open", "", None)
    item(4, "TEST-9", "closed", "Duplicate of TEST-7.", T0 + 50)
    item(5, "TEST-10", "closed", "Could not reproduce; abandoned.", T0 + 50)
    item(6, "TEST-11", "closed", "Trimmed two duplicate links.", T0 + 50)
    con.commit()
    con.close()
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.sessions, self.requests = write_eve(d)
        self.intake = write_intake(d)
        self.wt = write_wt(d)
        self.state = Path(d) / "state"
        self.state.mkdir()
        self.cfg = {"sources": [
            {"type": "eve", "sessions_dir": str(self.sessions), "requests": str(self.requests),
             "team_senders": ["Teammate"]},
            {"type": "intake", "db": str(self.intake), "labels": {"c1": "Client One"}}],
            "watchtower_db": str(self.wt)}
        self.write_cfg()
        self.patch = mock.patch.object(cc, "_state_dir", lambda: self.state)
        self.patch.start()
        cc.reset_for_tests()

    def tearDown(self):
        self.patch.stop()
        cc.reset_for_tests()
        self.tmp.cleanup()

    def write_cfg(self):
        (self.state / cc.CONFIG_NAME).write_text(json.dumps(self.cfg))

    def rows(self, now=T0 + 10 * 86400):
        return cc.payload(now=now)["rows"]


class AdapterTests(Base):
    def test_history_clusters_each_route_and_reloads_a_replaced_snapshot(self):
        snapshot = self.state / "history.json"
        chats = [
            {"chat": "group-address", "client": "Example Client", "messages": [
                {"timestamp": T0 + 10, "direction": "outbound", "text": "Reply"},
                {"timestamp": T0, "direction": "inbound", "text": "First topic"},
                {"timestamp": T0 + 7200, "direction": "inbound", "text": "Second topic"},
                {"timestamp": "invalid", "direction": "inbound", "text": "Ignore"},
            ]},
            {"chat": "mail@example.test", "client": "Example Client", "messages": [
                {"timestamp": T0, "direction": "inbound", "text": "Email topic"},
            ]},
            {"chat": "outbound-only", "client": "Example Client", "messages": [
                {"timestamp": T0, "direction": "outbound", "text": "No customer message"},
            ]},
        ]
        snapshot.write_text(json.dumps({"chats": chats}))
        self.cfg["sources"].append({"type": "history", "snapshot": str(snapshot)})
        self.write_cfg()
        history_rows = [row for row in self.rows() if row["system"] == "history"]
        self.assertEqual(
            [(row["chat"], row["topic"], row["messages"], row["replies"]) for row in history_rows],
            [("group-address", "Second topic", 1, 0), ("group-address", "First topic", 1, 1),
             ("mail@example.test", "Email topic", 1, 0)],
        )
        self.assertEqual(len({row["id"] for row in history_rows}), 3)
        chats[0]["messages"].append({"timestamp": T0 + 30, "direction": "inbound", "text": "More"})
        updated = snapshot.with_suffix(".tmp")
        updated.write_text(json.dumps({"chats": chats}))
        updated.replace(snapshot)
        row = next(row for row in self.rows() if row["id"] == history_rows[1]["id"])
        self.assertEqual(row["messages"], 2)

    def test_eve_rows_split_by_gap_and_join_tickets(self):
        eve = sorted((r for r in self.rows() if r["system"] == "eve"), key=lambda r: r["start"])
        self.assertEqual(len(eve), 2)
        first, second = eve
        self.assertEqual(first["client"], "Example Bakery")
        self.assertEqual(first["messages"], 2)  # system and team lines skipped
        self.assertEqual([t["ref"] for t in first["tickets"]], ["SITE-TEST-1"])
        self.assertEqual(first["topic"], "Add holiday hours banner")
        self.assertEqual(first["reception_models"], ["proxy/test-reception-1"])
        self.assertEqual(first["worker_models"], ["test-worker-1"])
        self.assertEqual(first["outcome"], "completed")
        self.assertEqual(first["duration_s"], 600 - 10)  # first message to ticket close
        self.assertEqual(first["session_id"], "11111111-2222-3333-4444-555555555555")
        self.assertEqual(first["chat"], "chat-eve")  # lets other views match a row to its client
        self.assertEqual(second["tickets"], [])
        self.assertEqual(second["outcome"], "completed")  # answered directly

    def test_intake_filters_echo_reactions_and_private_channel(self):
        intake = sorted((r for r in self.rows() if r["system"] == "intake"), key=lambda r: r["start"])
        self.assertEqual(len(intake), 2)  # topic split inside the 90 min gap
        a, b = intake
        self.assertEqual(a["client"], "Client One")
        self.assertEqual(a["messages"], 1)
        self.assertEqual(a["topic"], "Schedule page fix")
        self.assertEqual([t["ref"] for t in a["tickets"]], ["TEST-7"])
        self.assertEqual(a["reception_models"], ["test-router-1"])
        self.assertEqual(a["outcome"], "completed")
        self.assertIsNone(a["session_id"])
        self.assertEqual(a["chat"], "chat-1")
        self.assertEqual(b["outcome"], "open")
        self.assertEqual([t["ref"] for t in b["tickets"]], ["TEST-8"])

    def test_topic_split_off_merges(self):
        self.cfg["topic_split"] = False
        self.write_cfg()
        intake = [r for r in self.rows() if r["system"] == "intake"]
        self.assertEqual(len(intake), 1)
        self.assertEqual({t["ref"] for t in intake[0]["tickets"]}, {"TEST-7", "TEST-8"})

    def test_gap_setting_changes_clusters(self):
        cc.save_settings({"gap_minutes": 600})
        eve = [r for r in self.rows() if r["system"] == "eve"]
        self.assertEqual(len(eve), 1)
        with self.assertRaises(ValueError):
            cc.save_settings({"gap_minutes": 1})
        saved = json.loads((self.state / cc.CONFIG_NAME).read_text())
        self.assertEqual(saved["gap_minutes"], 600)
        self.assertEqual(len(saved["sources"]), 2)  # sources preserved

    def test_ticket_outcomes(self):
        t, _ = cc._wt_tickets(self.cfg, ["TEST-9", "TEST-10", "TEST-11", "TEST-8"])
        self.assertEqual(t["TEST-9"]["outcome"], "duplicate")
        self.assertEqual(t["TEST-10"]["outcome"], "failed")
        self.assertEqual(t["TEST-11"]["outcome"], "completed")
        self.assertEqual(t["TEST-8"]["outcome"], "open")

    def test_hand_closed_ticket_names_the_closing_engine(self):
        con = sqlite3.connect(self.wt)
        body = {"resolution": {"summary": "Done.", "engine": "claude"},
                "token_usage": {"attempts": [{"role": "worker", "engine": "codex",
                                              "models": [{"model": "test-worker-1"}]}]}}
        con.execute("insert into items values (9, 'TEST', 'TEST-12', 'closed', '', ?, ?)",
                    (json.dumps(body), T0))
        con.commit()
        con.close()
        t, _ = cc._wt_tickets(self.cfg, ["TEST-12"])
        self.assertEqual(t["TEST-12"]["models"], ["test-worker-1", "claude"])

    def test_unanswered_without_ticket_is_no_request(self):
        row = {"refs": [], "pending_requests": [], "reply_ts": [], "last_client": T0, "start": T0}
        done = cc._finish(dict(row), {}, T0 + 2 * 86400, 5400)
        self.assertEqual(done["outcome"], "no_request")
        fresh = cc._finish(dict(row), {}, T0 + 600, 5400)
        self.assertEqual(fresh["outcome"], "open")

    def test_unconfigured_is_empty_and_app_hidden(self):
        (self.state / cc.CONFIG_NAME).unlink()
        cc.reset_for_tests()
        self.assertFalse(cc.configured())
        self.assertEqual(cc.payload()["rows"], [])


class CacheTests(Base):
    def test_unchanged_sources_do_no_work_and_cache_persists(self):
        self.rows()
        parses, queries, builds = cc.COUNTERS["parse"], cc.COUNTERS["wt_query"], cc.COUNTERS["build"]
        self.assertEqual(parses, 3)  # one eve session, the request log, one intake store
        self.assertEqual(queries, 1)
        self.rows()
        self.assertEqual(cc.COUNTERS, {"parse": parses, "wt_query": queries, "build": builds})
        # A fresh process reads the persisted parse cache instead of sources.
        cc.reset_for_tests()
        self.rows()
        self.assertEqual(cc.COUNTERS["parse"], 0)
        # Touching one source re-parses only that source.
        os.utime(self.requests, ns=(1, 1))
        self.rows()
        self.assertEqual(cc.COUNTERS["parse"], 1)


def write_contacts(d):
    """A synthetic contact directory: a business with an owner, a staged
    prospect with no conversation, and a contact linked by send route."""
    path = Path(d) / "contacts.sqlite3"
    con = sqlite3.connect(path)
    con.executescript("""
    create table contacts (id text primary key, kind text, name text, role text, org_id text,
      client text, bym_org_id text, aliases text, notes text, status text, source text,
      stage text, next_step text, check_date text);
    create table contact_channels (id integer primary key, contact_id text, channel text,
      address text, status text);
    create table contact_routes (client text, name text, channel text, address text);
    insert into contacts values ('bakery','business','Example Bakery Co','client',null,null,
      'org-1','','','verified','t','trial','Call about plan','2026-01-02');
    insert into contacts values ('pat','person','Pat Baker','client-owner','bakery',null,null,
      '','','verified','t',null,null,null);
    insert into contacts values ('lee','person','Lee Prospect','other',null,null,'org-2',
      '','','verified','t','unpaid','Send card link','2099-01-01');
    insert into contacts values ('rio','person','Rio Route','client-owner',null,'rio-route',null,
      '','','verified','t',null,null,null);
    insert into contacts values ('quiet','person','Quiet Person','other',null,null,null,
      '','','verified','t',null,null,null);
    insert into contact_channels(contact_id,channel,address,status) values
      ('pat','phone','+15550101234','verified'),
      ('lee','email','lee@example.test','verified'),
      ('quiet','email','quiet@example.test','verified');
    insert into contact_routes values ('rio-route','Rio','whatsapp','chat-1');
    """)
    con.commit()
    con.close()
    return path


class ContactTests(Base):
    def setUp(self):
        super().setUp()
        d = self.tmp.name
        self.contacts = write_contacts(d)
        self.billing = Path(d) / "billing.json"
        self.billing.write_text(json.dumps({"ok": True, "last_success": "2026-01-01T00:00:00Z", "orgs": {
            "org-2": {"state": "trial_over_unpaid", "status": "trialing", "trial_active": False,
                      "has_customer": False, "has_subscription": False, "monthly_cents": None}}}))
        self.history = Path(d) / "history.json"
        self.history.write_text(json.dumps({"chats": [
            {"chat": "iMessage;-;(555) 010-1234", "client": "Unknown label", "messages": [
                {"timestamp": T0, "direction": "inbound", "text": "Hi from Pat"}]},
            {"chat": "LEE@example.test", "client": "Lee Prospect", "messages": [
                {"timestamp": T0 + 50, "direction": "outbound", "text": "Card link"}]},
            {"chat": "stranger@example.test", "client": "Stranger", "messages": [
                {"timestamp": T0, "direction": "inbound", "text": "Who am I"}]}]}))
        self.cfg["sources"].append({"type": "history", "snapshot": str(self.history), "system": "imessage"})
        self.cfg["contacts"] = {"db": str(self.contacts), "billing": str(self.billing)}
        self.write_cfg()

    def test_norm_address(self):
        n = cc.norm_address
        self.assertEqual(n("iMessage;-;+1 (555) 010-1234"), "+15550101234")
        self.assertEqual(n("555-010-1234"), "+15550101234")
        self.assertEqual(n("15550101234@s.whatsapp.net"), "+15550101234")
        self.assertEqual(n("Mail@Example.TEST"), "mail@example.test")
        self.assertEqual(n("iMessage;+;chat123"), "iMessage;+;chat123")
        self.assertEqual(n("chat-1"), "chat-1")

    def test_rows_take_directory_identity_with_label_fallback(self):
        p = cc.payload(now=T0 + 10 * 86400)
        rows = {r["chat"]: r for r in p["rows"]}
        pat = rows["iMessage;-;(555) 010-1234"]
        self.assertEqual((pat["contact"], pat["client"], pat["system"]), ("pat", "Example Bakery Co", "imessage"))
        self.assertEqual(rows["stranger@example.test"]["contact"], None)
        self.assertEqual(rows["stranger@example.test"]["client"], "Stranger")
        intake = [r for r in p["rows"] if r["system"] == "intake"]
        self.assertTrue(intake and all(r["contact"] == "rio" and r["client"] == "Rio Route" for r in intake))
        eve = [r for r in p["rows"] if r["system"] == "eve"]
        self.assertTrue(all(r["contact"] is None and r["client"] == "Example Bakery" for r in eve))

    def test_contact_entries_status_billing_and_pipeline_without_conversation(self):
        p = cc.payload(now=T0 + 10 * 86400)
        by = {e["id"]: e for e in p["contacts"]}
        self.assertNotIn("quiet", by)  # no stage and no conversation
        self.assertIn("bakery", by)
        pat = by["pat"]  # inherits the organisation's status; edits go to the holder
        self.assertEqual((pat["stage"], pat["status_contact"], pat["check_date"]), ("trial", "bakery", "2026-01-02"))
        self.assertEqual(pat["conversations"], 1)
        self.assertEqual(pat["systems"], ["imessage"])
        self.assertEqual(pat["org"], {"id": "bakery", "name": "Example Bakery Co"})
        lee = by["lee"]  # outbound-only thread: no conversation, still listed by stage
        self.assertEqual((lee["stage"], lee["conversations"]), ("unpaid", 0))
        self.assertEqual(lee["billing"]["state"], "trial_over_unpaid")
        self.assertFalse(lee["due"])
        self.assertEqual(p["billing_status"]["ok"], True)
        self.assertEqual(p["stages"], list(cc.STAGES))
        self.assertEqual([e["id"] for e in p["contacts"]][:3], ["bakery", "pat", "lee"])  # by check date

    def test_missing_contacts_db_and_billing_still_render(self):
        self.cfg["contacts"] = {"db": str(Path(self.tmp.name) / "nope.sqlite3"),
                                "billing": str(Path(self.tmp.name) / "nope.json")}
        self.write_cfg()
        p = cc.payload(now=T0 + 10 * 86400)
        self.assertTrue(p["rows"])
        self.assertNotIn("contacts", p)
        self.cfg["contacts"] = {"db": str(self.contacts), "billing": str(Path(self.tmp.name) / "nope.json")}
        self.write_cfg()
        p = cc.payload(now=T0 + 10 * 86400)
        self.assertIsNone(p["billing_status"])
        self.assertIsNone({e["id"]: e for e in p["contacts"]}["lee"]["billing"])

    def test_contacts_are_parsed_once_and_reparsed_on_change(self):
        cc.payload(now=T0 + 10 * 86400)
        before = dict(cc.COUNTERS)
        for _ in range(3):
            cc.payload(now=T0 + 10 * 86400)
        self.assertEqual(cc.COUNTERS, before)
        con = sqlite3.connect(self.contacts)
        con.execute("update contacts set stage='paying' where id='lee'")
        con.commit()
        con.close()
        p = cc.payload(now=T0 + 10 * 86400)
        self.assertEqual(cc.COUNTERS["parse"], before["parse"] + 1)
        self.assertEqual({e["id"]: e for e in p["contacts"]}["lee"]["stage"], "paying")

    def test_save_contact_status_calls_the_cli_with_source(self):
        log = Path(self.tmp.name) / "cli-args.json"
        cli = Path(self.tmp.name) / "contacts-cli"
        cli.write_text("#!/usr/bin/env python3\nimport json, os, sys\n"
                       f"open({str(log)!r}, 'w').write(json.dumps([sys.argv[1:], os.environ.get('CONTACTS_ACTOR')]))\n"
                       "if '--stage' in sys.argv and sys.argv[sys.argv.index('--stage') + 1] == 'paying':\n"
                       "    print(json.dumps({'ok': False, 'error': 'refused by cli'}), file=sys.stderr); sys.exit(2)\n"
                       "print(json.dumps({'ok': True, 'changed': {}}))\n")
        cli.chmod(0o755)
        self.cfg["contacts"]["cli"] = str(cli)
        self.write_cfg()
        out = cc.save_contact_status({"id": "lee", "stage": "Trial", "next_step": " Call\n Monday ",
                                      "check_date": "2026-12-14"})
        self.assertTrue(out["ok"])
        args, actor = json.loads(log.read_text())
        self.assertEqual(args, ["set", "lee", "--stage", "trial", "--next-step", "Call Monday",
                                "--check-date", "2026-12-14", "--source", cc.EDIT_SOURCE])
        self.assertEqual(actor, "ccc-client-inbox")
        cc.save_contact_status({"id": "lee", "check_date": ""})  # clearing passes an empty value
        self.assertEqual(json.loads(log.read_text())[0], ["set", "lee", "--check-date", "", "--source", cc.EDIT_SOURCE])
        with self.assertRaisesRegex(ValueError, "refused by cli"):
            cc.save_contact_status({"id": "lee", "stage": "paying"})
        for bad in ({"id": "lee", "stage": "vip"}, {"id": "lee", "check_date": "12/14"},
                    {"id": "../x", "stage": "trial"}, {"id": "lee"}):
            with self.assertRaises(ValueError):
                cc.save_contact_status(bad)


class StaticTests(unittest.TestCase):
    def test_public_hygiene(self):
        src = (ROOT / "ccc_server" / "client_conversations.py").read_text()
        self.assertIsNone(re.search(r"/home/|/Users/|@g\.us|@lid", src))

    def test_no_standalone_app(self):
        """The Clients tab is the only place; no separate app or redirect."""
        import server
        self.assertFalse((ROOT / "static" / "client-conversations").exists())
        with mock.patch.object(cc, "configured", lambda: True):
            ids = [a["id"] for a in server._resolve_apps(include_disabled=True)]
        self.assertNotIn("client-conversations", ids)
        self.assertNotIn("client-inbox", ids)
        with mock.patch.object(server, "USER_APPS_DIR", ROOT / "tests" / "no-such-apps-dir"):
            self.assertIsNone(server._load_application_html("client-conversations"))
            self.assertIsNone(server._load_application_html("client-inbox"))
        source = (ROOT / "server.py").read_text()
        self.assertNotIn("/view/client-inbox", source)
        self.assertNotIn("/view/client-conversations", source)
        # The data API behind the Clients tab stays.
        self.assertIn('"/api/client-conversations"', source)


if __name__ == "__main__":
    unittest.main()


class EveActivityTests(unittest.TestCase):
    def test_reads_writes_replies_and_silence_in_the_window(self):
        import tempfile
        rows = [
            {"type": "assistant", "timestamp": "2026-01-01T00:00:10Z", "message": {"content": [
                {"type": "tool_use", "id": "a", "name": "file_request", "input": {"title": "Ask"}}]}},
            {"type": "user", "timestamp": "2026-01-01T00:00:11Z", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "a",
                 "content": json.dumps({"id": "REQ-1", "ticketRef": "ABC-1"})}]}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:20Z", "message": {"content": [
                {"type": "tool_use", "id": "b", "name": "add_to_request",
                 "input": {"requestId": "REQ-1", "note": "more detail"}}]}},
            {"type": "assistant", "timestamp": "2026-01-01T00:00:30Z", "message": {"content": [
                {"type": "text", "text": "_(stayed silent: NO_REPLY)_"}]}},
            {"type": "assistant", "timestamp": "2026-01-01T09:00:00Z", "message": {"content": [
                {"type": "tool_use", "id": "c", "name": "list_my_requests", "input": {}}]}},
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            fh.write("\n".join(json.dumps(r) for r in rows))
        t0 = cc._iso_ts("2026-01-01T00:00:05Z")
        out, refs = cc._eve_activity(fh.name, t0, t0 + 60)
        self.assertEqual([e["kind"] for e in out], ["write", "write", "silent"])
        self.assertEqual(out[1]["ref"], "ABC-1")
        self.assertEqual(refs, {"ABC-1"})
