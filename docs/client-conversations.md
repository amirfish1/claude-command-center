# Client conversations

An app in the Apps home with one row per client conversation: a burst of
client messages on one topic, joined to the WatchTower tickets it produced.
It is read-only: it never sends anything to a client or a chat.

## Setup

The app appears once `~/.claude/command-center/client-conversations.json`
names at least one source. The file is local; keep client details out of the
repository.

```json
{
  "gap_minutes": 90,
  "topic_split": true,
  "sources": [
    {"type": "eve",
     "sessions_dir": "~/.claude/command-center/eve-sessions",
     "requests": "/path/to/pilot/data/requests.jsonl",
     "team_senders": ["Your name"]},
    {"type": "intake",
     "db": "/path/to/client-intake/<env>/intake.sqlite3",
     "labels": {"<client id>": "Display name"}}
  ],
  "watchtower_db": "~/.local/share/watchtower/queues.db"
}
```

`gap_minutes` and `topic_split` can also be changed in the app itself.

## Columns

| Column | Derived from |
|---|---|
| Client | eve: the session name after `·`; intake: `labels[client_id]`, else the client id |
| When | first client message of the conversation, shown in US Pacific time |
| Topic | the ticket or case title, else the first client message |
| Tickets | eve: request-log entries for this chat run filed during the conversation; intake: refs from route decisions and cases |
| Reception | eve: model on the agent's replies; intake: router model receipts within five minutes of the client's messages, or `rules` when routed without a model call |
| Workers | WatchTower worker-run models for the tickets, plus the engine of a session that closed one outside a worker run |
| Outcome | Open while any ticket is open; Failed when a ticket closed with unresolved items or a failure verdict; Completed otherwise. Without tickets: Completed when answered, No request when nothing was filed or said back after a day |
| Total time | first client message to the last ticket close (or later client message); without tickets, to the last reply; open conversations count up to now |
| System | the source adapter, `eve` or `intake` |

Each row from `/api/client-conversations` also carries `chat`, the source chat
id, so another local view can match a conversation to its client.

A conversation ends after `gap_minutes` with no client message. With topic
split on, an intake message that the router opened as a new case starts a new
conversation too. Bracketed system and team notes, emoji reactions, the
agent's own echoed messages and `team_senders` are not client messages.

Clicking a row opens the eve session in CCC, or the first ticket for intake
conversations, which have no CCC session. Ticket chips open the ticket card.

## Cost

Each source file is parsed only when its modification time or size changes;
parsed results persist to `~/.claude/command-center/cache/`. Tickets come from
one batched read of the WatchTower store. The page refreshes itself every
minute and when it becomes visible.

`GET /api/client-conversations/activity?id=<row id>` returns the tickets a conversation touched and a time-ordered list of what the agent and WatchTower did (read, write, reply, stayed silent, ticket events). Read-only; it reads one session file and the ticket store.
