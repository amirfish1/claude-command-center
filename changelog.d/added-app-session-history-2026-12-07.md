**Apps remember every session they have used.** "Use a session" now lists the
last 5 sessions used with the app above the search results, and a session that
an app used earlier shows the "Open <app>" button in its title bar, not only
the app's current agent. This includes the older sessions that the app's
sessions were continued from. "New agent" no longer drops the earlier sessions.
`GET /api/apps/routines` adds `sessions` (most recent first) and `related_sessions`.
On a phone the button is in the conversation header.
