# Spawn watch — alerts for shundos spawning now

The spawn watch searches, at a fixed interval, for spawns that will be shundos for the user's account and are on the shundo hunt list (see [product_requirements.md](product_requirements.md), *Shundo hunt list*), and sends a Discord message for each one not alerted yet. It is controlled from the Shundos watch tab.

## The service

[pogocoordinates.com](https://pogocoordinates.com) lists live Pokémon GO spawns, and tells which of them will be shiny for a linked trainer account. Its pages call a JSON API, `https://coordinates-api.pokemongopro.com`, which the watch calls the same way:

| Call | Use |
|---|---|
| `GET /pokemon/catalog?costumes=true` | The service's forms, each with its Pokédex number, its numeric identifier and its game master form name (`TAUROS_PALDEA_AQUA`), and the costumes spawning now (see [data_sources.md](data_sources.md), *pogocoordinates.com*). Public. |
| `POST /search` | The spawns matching a search, at most 10 for a logged-in account. Each holds an `encounter_id`, the Pokédex number and form, CP, level, IVs, the town, the despawn time and a `reveal_code`. |
| `GET /reveal/<reveal_code>` | The spawn's coordinates, as `lat,lng` in `coords`. Public, rate limited per hour. |
| `GET /users/me` | The logged-in account, which is how a token is checked. |

The site's terms forbid automated requests beyond what a single human user would generate. The watch stays within that: one search per check, with the watch's own checks never closer than 5 minutes apart and the others started by hand, and one reveal per new spawn alerted, which is a few an hour.

## Login

A search for shinies of the user's account needs the account's login token, which the site keeps in the browser's `localStorage` under `jwt` and sends as a `Bearer` header. The token carries no expiry.

- The Shundos watch tab's *Log in* button opens Chrome on a browser profile kept for this purpose, where the user logs in with Discord. The login completes only with the user approving the authorization on Discord's page, which is why it is not automated.
- The token is taken from the profile once the site accepts it, checked by `GET /users/me`, and stored in a file. A token merely present in the profile is not taken: one left by an interrupted login is not valid.
- A search refused for want of a valid token (401) turns the watch off and sends a Discord message asking to log in again.

## A check

1. Build the search from the hunt list: `species_forms` holds the service's identifier of every form the hunt list's entries stand for, matched by Pokédex number and game master form name; a species having an entry none of whose forms the service lists is asked for whole, in `pokemon_ids`. The search asks for shinies of the account (`shiny_only`), a 100% minimum IV, sorted by IV. A search on a form matches the spawns the service reports without a form, such as every ordinary Zorua for `ZORUA_NORMAL`. With the costume search on, the search also holds the costumed Pokémon the same hunt list rules select on the Costumed shundos board: a costume form by its form identifier, whether it spawns now or not and whether the service flags it as a costume or lists it as an ordinary form, such as `ZUBAT_HALLOWEEN_2026_01`; a costume worn on a form by its `costume_id`, which the service lists only while the costume spawns. A costumed Pokémon identified by its Bulbapedia code is left out, the service naming costumes by the game's names only.
2. Search.
3. Match each spawn to a hunt list entry. A spawn without a form is the form whose service name ends in `_NORMAL`, or the species' only form; one with a form is matched through the service's catalog by form name, suffix or identifier, ignoring case and punctuation: the service writes `Alola` for the suffix `ALOLA`. A spawn matching no hunt list entry is dropped, and so is one despawning within a minute. A spawn whose form matches nothing in the service's catalog is kept when its species has an entry on the hunt list, with the form as the service gives it in the alert, rather than being dropped on a form name the matching does not know. A spawn wearing a costume, by its `costume_id` or `costume`, or of a costume form, one the service lists as an ordinary form included, is matched to the costumed Pokémon searched for alone, and dropped otherwise: it is never the ordinary Pokémon of the hunt list.
4. Leave out the spawns already alerted, by `encounter_id`.
5. Reveal the coordinates of each new spawn. A spawn the service does not reveal keeps its `/reveal/` link instead, and a reveal refused for its rate (429) leaves the following spawns of the check with their link.
6. Send one Discord message per new spawn, with its Pokémon, IVs, CP, level, town, time left, its coordinates and the local time there, and record it as alerted. The local time comes from the time zone the coordinates fall in, found offline by `timezonefinder`; a spawn left with its link has none. The messages are sent in order and stop at the first that fails to send, which leaves it and the following spawns unrecorded, so the next check alerts them again.
7. Record the check, and delete the checks and alerts older than the retention period (7 days).

The service's catalog is kept as a snapshot in the source snapshots folder, fetched again when it is an hour old, which is how soon a costume starting to spawn is searched for.

## Timing

- The interval is set in the tab, in minutes, and is refused below 5.
- A check runs when the watch is on and the interval has passed since the last one, plus a random delay of up to 30 seconds.
- The tab's *Check now* button runs one check at once, whether the watch is on or not, however recent the last check, and whatever wait a 429 asked for. The watch's next check then waits the interval after it, unless its search did not reach the service (see below). A check never runs while another is running: the button reports it, and the watch skips its wake-up.
- A search that fails before reaching the service, for want of a network — a name not resolved, as on a computer waking up before its network is back, no route, a refused connection — is recorded as `network_unavailable`, and the next check runs a minute later rather than an interval later. Such a check adds no search to those the service sees, so the interval counts from the last check whose search may have reached it. A timeout or an error response is an ordinary failure.
- A search refused for its rate (429) postpones the next check by the wait the service asks for, when that is longer than the interval.
- The watch runs in a background thread of the application server, started by the first page load after the server starts, and reads its settings at every wake-up, every 30 seconds: turning it off stops the checks without restarting the server.

## Storage

- `SPAWN_WATCH_CONFIG` — one row: whether the watch is on, whether it searches for costumed Pokémon too, and the interval.
- `SPAWN_CHECK` — one row per check: its time, status, spawns found and alerts sent, and a note on failure.
- `SPAWN_ALERT` — one row per spawn alerted, by `encounter_id`: the entry, the spawn's details, its despawn time, its coordinates and reveal link, and when it was alerted.
- `~/.pokemon_go_collection/pogocoordinates_browser_profile/` — the browser profile used to log in.
- `~/.pokemon_go_collection/secrets/` — the login token and the Discord webhook URL, one file each, readable by the user alone. The webhook URL is set from the tab.
