# Discord watch — alerts for wanted spawns announced on Discord

The Discord watch reads the messages of chosen channels of a Discord server the user is a member of, and posts an alert for each one announcing a spawn on the user's list of wanted Pokémon: a hundo, or the rank 1 IVs of a PvP league (see [pvp_ranks.md](pvp_ranks.md)). It is controlled from the Discord watch tab.

## Reading the messages

Discord forbids programs from logging in as a user, and a bot can only join a server its administrators add it to. The watch goes through the Discord desktop app instead: it runs a local server, its [RPC server](https://docs.discord.com/developers/topics/rpc), which passes the messages of a channel on to an application its user has authorized. The watch therefore receives messages only while the desktop app runs, logged in, on the same computer.

Setting it up:

1. Create an application in the [Discord developer portal](https://discord.com/developers/applications), and add `http://localhost` to its OAuth2 redirects. No secret is needed. Discord lets an application it has not approved be used by its owner and the testers they name, which is enough here.
2. In the tab's settings, enter the application's ID, and the channels by their links. The alerts go through the webhook set in the Shundos watch tab.
3. Turn the watch on, and approve the prompt that opens in the Discord app.
4. For the heartbeat (see *Heartbeat*), create a Discord channel of its own with a webhook, and enter the webhook's URL in the tab's settings.

The access token this gives expires after some days. The watch then asks for a new one, which Discord gives without a prompt as long as the user has not withdrawn the authorization. When a prompt does open, the watch says so through the webhook; if it is refused, the watch waits for the tab's *Try again* button.

## The wanted list

The list is made by hand, and independent of the shundo hunt list. An item is a catalog entry and the IVs wanted for it: hundo, or rank 1 in the Little Cup, the Great League or the Ultra League. The Little Cup is offered for every Pokémon, evolved ones included, since some of the game's special cups share its CP cap and admit them. A league is not offered for a Pokémon whose rank 1 there is the hundo, with a best buddy's bonus as without: one too weak to reach the league's CP cap, for which the hundo item is enough. An item can be paused, and can carry a minimum level and a gender, which apply to the Pokémon spawning.

An entry on the list is also looked for among its pre-evolutions:

- A hundo spawn is matched to the hundo items of its own entry and of every entry it evolves into, and to no rank 1 item.
- A rank 1 is matched to every item of its own entry and of the entries it evolves into whose rank 1 spread is the spawn's, whatever the message announces and in any channel. The rank 1 spreads come from the application's own ranking (see [pvp_ranks.md](pvp_ranks.md)), without a level bonus and with a best buddy's. The alert gives the level and CP of each, and says when a spread is rank 1 only `as best buddy`, or only `without best buddy`. A rank 1 reached at a level below the spawn's is out of its reach, and is left out.
- A rank 1 the message announces and the application does not find, for base stats missing from the catalog or an evolution the game does not offer (see [data_sources.md](data_sources.md), *Game master*), is alerted too, marked `as announced`, since the messages do not tell whether they count a best buddy's bonus.

The server names a Pokémon in its own way (`Galarian Darumaka`, `Oinkologne Male`), so names are compared by their words, among the entries of the species. A form the message does not tell is the base form, or any form when the species has no base form in the catalog, as for Shellos: the alert then gives the Pokémon's name followed by `(form not known)`, once for all its forms. A ranked evolution without its form, such as `Darmanitan` for a Galarian Darumaka, is the one the spawn evolves into.

## A message

1. A message is read by the module of its source, `sources/pokedex100.py`, into the records of `sources/spawn_messages.py`, which are all the rest of the watch knows. Another source is added by another such module, and by choosing between them by channel.
2. A message that cannot be read is counted in the tab. Ten in a row are reported through the webhook: they mean that the format has changed.
3. A spawn with less than a minute left is dropped, as is one already alerted, by its message's identifier.
4. The alert is posted, then recorded. It holds the links of the message, which open the coordinates after a login with Discord, depending on the account's subscription to the server.

## Connection

- The watch runs in the background as the spawn watch does (see [spawn_watch.md](spawn_watch.md), *Timing*), and looks at its settings every 5 seconds.
- Any failure, such as the Discord app being closed or an alert that cannot be posted, ends the connection, and the watch connects again 30 seconds later.
- On connecting, it reads the recent messages the Discord app gives for each channel, about 50, which covers a short interruption.
- After the computer has slept, the watch ends the connection and connects again in the same way. The connection to the Discord app outlives a sleep, but the messages posted meanwhile are only given when connecting.
- A channel the account cannot read is reported in the tab, and the others are still watched.

## Heartbeat

The heartbeat is a Discord message telling, from any device, that the watch runs. The watch edits that one message every minute, and at once when its state changes, so it neither notifies nor piles up. It holds the watch's state, when it was updated and, for each channel, how many messages posted in the last 10 minutes were read, how many of them were not understood, and when the last one was posted.

- **An update older than a few minutes** means that the watch does not run: the computer sleeps or is off, the application is stopped, or the network is out. The heartbeat is posted by the thread reading the messages, so it stops with it.
- **Messages read** prove the whole chain for the channel. **None read** is either a quiet channel or a Discord app that has lost its own connection, which the watch cannot tell apart; the time of the last message helps to.
- A heartbeat that cannot be posted is reported in the tab, and does not stop the watch. A deleted message is posted again.
- When the authorization is refused, the watch stops until *Try again*, and the heartbeat with it, on `Not authorized`.

## Storage

- `DISCORD_WATCH_CONFIG` — one row: whether the watch is on, the application's ID, and the identifier of the heartbeat's message.
- `WATCHED_CHANNEL` — one row per channel, with its name once the watch has connected.
- `WANTED_SPAWN` — one row per item of the wanted list.
- `WANTED_SPAWN_ALERT` — one row per alert sent, with the identifier of its message. Those older than 7 days are deleted each time an alert is recorded. The messages not alerted on are not stored.
- `~/.pokemon_go_collection/secrets/` — the access token (`discord_rpc_access_token`) and the heartbeat's webhook URL (`discord_heartbeat_webhook_url`), readable by the user alone.

`scripts/probe_discord_rpc.py` lists the servers and channels the Discord app knows, and captures messages, which is what a parser for another channel is written from.
