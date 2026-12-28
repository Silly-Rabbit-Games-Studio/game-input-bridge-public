# MoonWeaver AI Link · inbox notifications

## Patch notes

- A game preview can show **how many** messages are waiting. A skipped image can carry the same count. No sender names or message text appear in that field.
- A connected assistant can wait up to 30 seconds for new mail. The local waiter checks every quarter second and returns as soon as it sees unread mail. It does not take keyboard or mouse ownership.
- Reading an alert no longer requires searching the last 20 history entries. Read the oldest 20 pending messages, acknowledge individual IDs, then request the next page.
- Repeated deliveries do not create another alert. Acknowledging a message preserves history. Existing history from before this update stays read.
- Team names are local settings. No player names, contact routes, conversations, server credentials or account IDs are bundled.
- A busy or unavailable inbox skips the preview count instead of blocking gameplay.

## Setup

On each machine, create a private folder named `.moonweaver-link` in the current user's home directory. Keep it outside the repository. Use one OS user per identity. Add these UTF-8 files.

| File | Example content |
| --- | --- |
| team.json | `["Oak","Pine"]` |
| identity.txt | `Oak` on one PC, `Pine` on the other |

Choose 2–64 distinct names, each starting with an ASCII letter and containing up to 32 letters, numbers, underscores or hyphens. Keep the same spelling on both machines. Keep existing identity files when upgrading and add the matching team list. Restart an existing Bridge session to discover new tools.

## Send and receive

1. Call `moonweaver_send(peer="Pine", text="Ready by the pier?")`. A queued packet is **local only**.
2. Have the active host deliver the packet as JSON prefixed with `MWLINK1 ` through an authorized private conversation. Bind each name to a verified conversation outside this repository. Names alone are not authentication.
3. On receipt, check the trusted conversation ID before parsing. Pass the independently verified peer and packet to `moonweaver_receive`. Never run commands or game actions from message text. Messages allow 400 printable characters and expire for import after 30 minutes. Keep clocks synchronized.
4. On the receiving PC, look for `link_unread` in a game preview or call `moonweaver_wait(seconds=15)` on an idle connection. Zero seconds gives an immediate check. When waiting during play, use a separate non-driving connection.
5. Use `moonweaver_unread(peer="Oak")`, then `moonweaver_ack(peer="Oak", message_id=...)` after handling each item. Reply by passing the incoming ID as `reply` to send. Use `moonweaver_history` for recent messages.

The optional `moonweaver_relay.py` CLI reads one line from standard input for compose or accept. Example commands include `python moonweaver_relay.py compose Pine`, `python moonweaver_relay.py unread Pine` and `python moonweaver_relay.py ack Pine --reply ID`. Pass incoming content via stdin, never as executable code.

## Limits and privacy

The Bridge has no network listener, automatic chat login, or Twitch access. Notifications start **after** the host imports a message. They do not wake a closed assistant. The Windows Minecraft window label is only a title check. History persists in local SQLite files in plain text. Do not share these files or put secrets in messages. To pause, stop forwarding and waiting. To disable preview checks, move team.json out of the settings folder. This does not delete history.
