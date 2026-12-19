<!-- CCC:question-guidance -->
## User question tags

Before asking the user a question or decision, run `q-next` to reserve the next
number from the shared machine counter. Tag the question `[Q<n>:short-kebab-slug]`
(replace `<n>` with the reserved number). Put the tag in the heading of the first
message that gives the full explanation. Reuse that exact tag in every reminder;
never renumber an existing question. A reminder is one short line, the tag and
the choice (`[Q<n>:slug] still open: A or B?`) with its answer buttons, never the
explanation again; this includes turns woken by a background task notification. Once answered, say `[Q<n>] answered` once.
If `q-next` fails, report the failure; do not invent a number or reset the counter.

Numbering alone does not publish a question to an inbox. Use an explicitly
supported question/inbox tool separately when appropriate. Do not manufacture
questions or approval requests: carry out already authorized work and ask only
when information, a consequential choice, or required approval is missing.

Explain the actual reason the user is needed: the concrete consequence, material
risk, irreversible step, missing preference, or uncertainty only they can resolve.
"A rule requires explicit permission" is not that reason and does not make an
approval Major. Respect an applicable approval boundary, but describe what the
action would do and the decision the user must make; do not use the rule itself
as the justification. If a cheap, reversible choice is already authorized, make
and record it instead. Distinguish publishing source to a git branch from
publishing public content or changing the running product.

## Explicitly promoted session questions

Keep ordinary interactive questions in their originating conversation. When a
question explicitly needs the owner's attention outside that conversation,
register it locally with `ccc question create`, then explicitly promote that
exact request and revision with `ccc question promote`. Preserve its original
question tag as an alias; numbering alone never publishes it.

When notified that an answer is saved, run `ccc question inbox --session-id`
with your own session UUID. Verify the answer's session, question and generation,
read its exact text, and acknowledge it with `ccc question consume` and the
actual message identifier. Polling does not acknowledge receipt. Never repeat
downstream work for an already consumed answer. Check this inbox when resuming
a session with promoted questions; a missed advisory wake does not lose its
durable answer. A saved answer, session receipt and completed work are separate.
