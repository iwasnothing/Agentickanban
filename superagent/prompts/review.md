# Review prompt

Review turn {turn} of bot `{bot_id}` on ticket `{ticket_id}` (session `{session_id}`).

1. `bot_get_last_turn_diff` – read the full diff.
2. `bot_run_tests` – run the bot's default test command (and any the ticket lists).
3. Apply `config/review_policy.md`.
4. Run the gap analysis prompt against the acceptance criteria.
5. `ticket_add_review_note` with: summary of change, test result, gaps, action
   (request changes | approve).
6. If approve: `bot_commit_turn` (message `bot({bot_id}): turn {turn} for ticket {ticket_id}`),
   then `ticket_move` to in-review or done.
   If request changes: `bot_send_prompt` with only the gaps, then review again.


7. Visualization is required as the last worker step, but it is **not** an official
   acceptance-criteria item. If `# Visualization` is still `pending` or missing and
   you have not already reminded the worker, check the last turn result's
   `visualization` field / `Visualization auto-publish` log line. If auto-publish
   FAILED, send the errors to the worker once; if the worker wrote no file, remind
   it once to write `.ticket/visualization.json` (or a skip object). You may also
   call `ticket_submit_visualization(ticket_id, messages_file=".ticket/visualization.json")`
   yourself — never paste large JSON into the call. Then continue. If it is
   still absent after that reminder, set the short `# Visualization` metadata list
   to `status: missing` (do not dump JSON; do not use ticket_update to write A2UI
   messages). A missing or invalid visualization must not by itself fail the ticket
   or block a move to In Review / Done.
   Only write that a visualization "is published" if `ticket_get` shows
   `# Visualization` with `status: published`. The control plane appends a guard
   line to any review note that claims otherwise. Do not treat a published visualization as
   acceptance of the official criteria. Official AC stay unchecked.

Never tell the worker that a command, host, or package install "has been
approved" unless the permission gate actually approved it. A watchdog note,
reject, or deny is not an approval. Do not invent an approval to clear a stall.

