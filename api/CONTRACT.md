# The analytics API: what is stored and what is served

`https://analytics.ladaseattle.com/api/v1/...`: JSON over one DynamoDB table. The loader (`pipeline/load_db.py`)
writes the items after a publish; the API (`api/app.py`, one Lambda function) reads them, and writes one thing of
its own: votes. Key formats live in
`api/store.py` and nowhere else. The files under `<team>/api/` (`API.md`) stay as they are; this is beside them.

## Words

- **team**: a team's slug (`tk`, `bw`, `bt`, `df`, `y`, `r`). A team with `"unlisted": true` in its roster
  (`mlhzpvuv`) is stored and served by direct address only: it is in no list, search or leaderboard, and its persons
  have no names.
- **game**: a game as one team filmed it, `<date>-vs-<opponent code>`, unique within its team. A game between two
  LADA teams is two games, one per team; they share `sportninja_id`.
- **person**: one human, `p` + five characters, the same on every team. In LADA a player owns one jersey and wears it
  on every team, so number + surname finds the person; the exceptions are data, not rules (a second number, a guest in
  someone else's number).
- **person ref**: `{"id", "number", "name"}`: the person, the number worn in that game, the surname.
- **season**: `"2026-27"`, August to July (`store.season_of`).
- **side** of a highlight: `"for"` / `"against"` (goals), `"theirs"` (an opponents' penalty), `null` (our penalty, a
  moment). The feed calls this `team`; here `team` is always a slug.

## Items

Every item has `kind`. Index keys (`g1pk`/`g1sk`, `g2pk`/`g2sk`) are set as listed; an unlisted team's items have no
`g2` keys. In the table the indexes are named `by-person` (g1) and `by-date` (g2): DynamoDB wants three characters.

| kind | pk, sk | index keys | attributes |
|---|---|---|---|
| `team` | `TEAM`, `<team>` | | `team`, `name`, `short_name`, `lada_team_id`, `listed`, `games` (count), `record {w, l, t}`, `updated` (latest game date or null) |
| `person` | `PERSON`, `<id>` | | `id`, `name` (surname, `""` on an unlisted team), `first_name` (or null), `listed`, `jerseys [{team, number, role: skater/sub/goalie, lada_player_id}]` |
| `game` | `TEAM#<team>`, `GAME#<game>` | g2: `GAMES`, `<date>#<team>#<game>` | `team`, `id`, `date`, `season`, `title`, `subtitle`, `time`, `rink`, `opponent {code, name}`, `lada_game_id`, `sportninja_id`, `goals_on_video`, `score`, `shots`, `periods`, `penalty_kills [{period, start, end, player: person ref or null}]`, `stoppages`, `video_url`, `video_ends_early`, `page_url`, `feed_url` (the game's file in the old feed, which holds the ice maps), `highlights` (count) |
| `player_game` | `GAME#<team>#<game>`, `P#<id>` | g1: `PERSON#<id>`, `G#<date>#<team>#<game>`; g2: `PG#<season>`, `<date>#<team>#<game>#<id>` | `person`, `team`, `game`, `date`, `season`, `opponent {code, name}`, `rink`, `result` (W/L/T, the game's `score.result`), `number`, `name`, `sub`, `lada_player_id`, `shifts` (count), `toi`, `play`, `avg_shift`, `median_shift`, `longest_shift`, `shortest_shift`, `plus_minus`, `role`, `role_share`, `periods`, `goals`, `assists`, `penalties` (counts in this game), `positioning` (the game's parts for this player, or null) |
| `shifts` | `GAME#<team>#<game>`, `S#<id>` | | `person`, `number`, `shifts [{period, start, end, duration, play, start_in_period}]` |
| `highlight` | `GAME#<team>#<game>`, `H#<nn>` | g2: `CLIPS`, `<date>#<team>#<game>#<nn>` | `id` (`<team>/<game>/<nn>`), `team`, `game`, `date`, `season`, `opponent`, `n`, `type` (goal/penalty/moment), `side`, `title`, `t`, `period`, `t_in_period`, `clip_url`, `poster_url`, `note`, `scorer` (person ref or null), `assists [person ref]`, `player` (person ref or null: ours in the box), `on_ice [person ref]` |
| `person_clip` | `PERSON#<id>`, `C#<date>#<team>#<game>#<nn>` | | `parts` (of `scored`, `assisted`, `penalised`, `on_ice`), and the highlight's `id`, `team`, `game`, `date`, `opponent`, `type`, `side`, `title`, `period`, `t_in_period`, `clip_url`, `poster_url`, `note` |

`nn` is the highlight's place in the game's list, from 01, two digits. Times and durations are seconds as in the
feed. Numbers are stored as DynamoDB numbers (`store.to_db`) and served as JSON numbers (`store.from_db`).

## Where the loader takes each thing

For a game of team `<team>`, after `build_site.py` has run:

- the feed's game file `docs/<team>/api/games/<game>.json`: everything it has (header, `players[]`, `shifts[]`,
  `highlights[]` with `on_ice`), so the API's numbers are the site's;
- `teams/<team>/games/<game>/game.json`: `sportninja_id`; each goal's `scorer` and `assists` (jersey numbers; ours
  only on a `for` goal: an `against` goal's are the opponents' and are dropped); `positions.players[<number>]` as
  `positioning`; `guests`;
- the highlights of the two files pair up by position (same order, same count; a mismatch stops the load of that game
  with a message);
- `teams/<team>/roster.json`: the team item and `listed`.

Persons: the `person` items are the record. The loader reads them all, maps `(team, number)` to an id through
`jerseys`, and resolves each of the feed's players by team, number and surname: the jersey's holder if the surname is
his (or the team is unlisted); else a guest, who is the one person of that surname with a jersey on this team, else
the one person of that surname anywhere, else a new person with no jersey. A roster row no person holds yet gets the
person with the same number and surname on another listed team, else a new person; every person made or changed is
printed. Roster `aliases` (a second number) are jerseys of the same person. The loader never deletes a person.

What follows from "the person items are the record":

- A jersey stays with its holder when the roster's surname for it changes (a spelling fix), and the person takes the
  new surname; so a number handed to a different player keeps the old player's id until someone moves it. The loader
  prints every such change (`changed <id> ...: name 'A' -> 'B'`): read it.
- A guest no rule can place is a person without a jersey; added to a roster later under a number, he becomes a second
  person. Join the two with an override.
- Overrides (`load_db.py people|all --overrides FILE`, kept outside the repo) say what the rosters can't:
  `same_person` (rows that are one person although the numbers differ) and `first_names`. They are needed once: a
  later load without them undoes nothing.
- A load of one game brings every roster into the persons first, so a guest from another team is found, not made.

Loading a game replaces it: the new items are written over the old, the old ones the new don't replace (and their
`person_clip` items) go, then the `game` item is written, then the `team` item's `games`, `record` and `updated`.
The two files' highlights must agree in count, type, side and time, and two numbers of one game can't be one person:
either stops that game's load with a message.

## Endpoints

All `GET` (and `HEAD`) but a vote's `PUT` and `DELETE`, under `/api/v1`. Success: `200`, `Content-Type: application/json; charset=utf-8`,
`Cache-Control: public, max-age=300`. Failure: `{"error": {"code", "message"}}` with `Cache-Control: no-store` and
`400` (`bad_request`: a wrong parameter value, named in the message), `404` (`not_found`), `405`
(`method_not_allowed`, with `Allow`) or `500` (`internal_error`), and under `/me` also `401`, `409` and `503`
(below); never `403`, which the site's distribution turns into its
not-found page. `OPTIONS` answers an empty `204`; CloudFront adds `Access-Control-Allow-Origin: *` to everything.
Unknown query parameters are ignored; an empty value counts as absent; the fixed vocabularies are case-sensitive. Lists are newest first unless said. Items are served
without `pk`, `sk`, `g1pk`, `g1sk`, `g2pk`, `g2sk` and `kind`.

| Path | Query | Answer |
|---|---|---|
| `/teams` | | `{teams: [team]}`, listed teams, by name |
| `/teams/{team}` | | `{team, roster: [{id, name, first_name, number, role, lada_player_id}]}`: persons with a jersey on it, skaters, then goalies, then subs, each by number |
| `/teams/{team}/games` | `opponent` (code), `rink`, `from`, `to` (dates, inclusive), `result` (W/L/T) | `{games: [game summary]}`; a summary is the game item without `periods`, `penalty_kills`, `stoppages` |
| `/games/{team}/{game}` | `include=shifts` | `{game, players: [player_game], highlights: [highlight]}`, players by `toi` descending, highlights in game order; with `include=shifts` also `shifts: {<person id>: [...]}` |
| `/players` | `q` | `{players: [person summary]}`: listed persons, by name; `q` matches the start of `name` or `first_name` without case, or a jersey number exactly; a summary is `{id, name, first_name, jerseys}` |
| `/players/{id}` | `season` (default: the latest with a game) | `{player: person, season, totals, teams: [{team, ...totals}], recent: [player_game, the last 5]}` |
| `/players/{id}/games` | `team`, `season`, `from`, `to` | `{games: [player_game]}` |
| `/players/{id}/clips` | `part`, `type`, `team`, `limit` (default 100) | `{clips: [person_clip]}` |
| `/clips` | `team`, `type`, `side`, `limit` (default 50, at most 200), `before` (a `next` from an earlier answer) | `{clips: [highlight], next}`; `next` is null at the end |
| `/leaderboards` | `stat` (required), `team`, `season` (default: the latest), `from`, `to`, `opponent`, `rink`, `role` (D/F: only games played in that role), `min_games`, `limit` (default 25) | `{stat, season, rows: [{rank, player: {id, name, first_name, numbers, teams}, value, games}]}` |
| `/opponents/{code}` | `team` (required) | `{team, opponent {code, name}, record {w, l, t}, goals {for, against}, games: [game summary], clips: [highlight, goals only]}` |
| `/search` | `q` (required, 2+ characters) | `{players: [person summary], teams: [team], games: [game summary]}`: games whose date starts with `q`, or whose opponent code equals it or opponent name contains it, without case; at most 20 of each |
| `/me` | | the signed-in caller (below): `{player: person or null, teams: [{lada_team_id, lada_player_id, team, person, captain}], expires}` |
| `/openapi.json` | | the OpenAPI 3.1 description of all of the above |

**totals** (a player's, over the player-games chosen): `games`, `shifts`, `toi`, `play`, `toi_per_game`,
`avg_shift` (toi / shifts), `plus_minus`, `goals`, `assists`, `points`, `penalties`, `role` (`D` or `F` by the more
games, null with none), `role_games {D, F}`.

**leaderboard stats**: `goals`, `assists`, `points`, `penalties`, `plus_minus`, `games`, `shifts`, `toi`: sums;
`toi_per_game`, `avg_shift`: from the sums, and only players with `min_games` games (default 3 for these two, 1
for the others). Descending; ties share a rank and sort by name. One row per person across teams unless `team` is
given. `numbers` and `teams` are those of the games counted.

Settled while building (the tests in `api/tests/` hold each):

- `/teams/{team}` and `/opponents/{code}` answer the whole team item under `team`; a roster has one row per person,
  under the first of his jerseys on the team.
- `/players/{id}`: `recent` and `teams` are of the season chosen, `teams` latest played first; a person without
  games has `season: null` and zero totals.
- totals: `play` sums the games that have it (null when none does); `toi_per_game` and `avg_shift` are rounded to
  0.1 s; `role` is null on a tie.
- leaderboards: ranks go 1, 2, 2, 4 on the rounded value; ties sort by surname, first name, id; `limit` cuts after
  ranking; `min_games` applies to every stat.
- `opponent` and `rink` filters match the whole value without case.
- `/clips`: a `limit` over 200 is 200; `next` is null exactly when nothing more matches.
- `/opponents/{code}`: `404` when the team never played that code; `goals` are the final scores'; `clips` are both
  sides' goals, newest first.
- `/search` finds a team by its slug, or by a part of its name or short name.
- `include` takes a comma-separated list; `shifts` is the one value so far.

## Sign-in

Paths under `/me` are about the caller and take the LADA sign-in token the LADA app already holds, in the
`Authorization` header, raw or after `Bearer `. No password comes here and no token is stored (`api/auth.py`).

- The token is a JWT signed with a secret only LADA has, so it is believed only after LADA accepts it:
  `GET Team/{team}/Player/{player}` on LADA's API with the same token, the pair taken from the token's `tpd` claim
  (LADA team id -> the caller's player id on it); up to three teams are tried, a `404` meaning "no longer on that
  one". `200` is yes and is remembered for 10 minutes in the function's memory, by the token's hash.
- `401` `unauthorized`: no token, not a LADA token, expired, refused by LADA, or on none of LADA's teams. `503`
  `lada_unavailable`: LADA couldn't be reached or said neither yes nor no (it answers `500` to a forged token): try
  again, don't sign out. Never `403`.
- The caller is placed by LADA's ids: a team by its `lada_team_id`, the person by the jersey with that team and
  `lada_player_id`; `player` is the person most of the token's teams agree on, or null for someone on no roster here.
- Answers under `/me` carry `Cache-Control: no-store`, and the distribution keeps nothing of them and refuses plain
  HTTP there (`infra/site.yml`).

## Votes

A signed-in caller likes or dislikes a clip; the counts are public, who voted never is. The first thing the API
writes: the function may write the two kinds of item below and nothing else (`infra/api.yml`).

- **actor**: who a vote is by, from the checked token: its `sid` (LADA's player id), else `g:` + its `gid`. Any LADA
  account votes, on a roster here or not. Never served to anyone.
- **clip**: a clip's name within its game, the file name of its `clip_url` without the extension (`goal-3`,
  `penalty-1`, `moment-2`). A vote hangs on that, not on the highlight's place in the list (`nn`), so it stays with
  its clip when a game is loaded again with one more highlight. Every highlight and person clip is served with
  `clip` and `votes: {likes, dislikes}` (zeros without votes).

| kind | pk, sk | index keys | attributes |
|---|---|---|---|
| `vote` | `VOTER#<actor>`, `V#<team>#<game>#<clip>` | | `actor`, `team`, `game`, `clip`, `value` (1 or -1), `at` (UTC, `YYYY-MM-DDTHH:MM:SSZ`) |
| `votes` | `VOTES#<team>#<game>`, `<clip>` | g2: `VOTES`, `<team>#<game>#<clip>` | `team`, `game`, `clip`, `likes`, `dislikes` |

A vote and its clip's counts change in one transaction, conditional on what the vote was before, so the counts are
always the sum of the votes; a change that loses a race is read and written again, three writes in all, then `409`
`conflict`. Loading a game touches neither kind. A clip whose votes were all taken back keeps its counts item at
zero and is in no top list.

| Method, path | Body or query | Answer |
|---|---|---|
| `PUT /me/votes/{team}/{game}/{clip}` | `{"value": 1}` or `{"value": -1}` | `{vote: {team, game, clip, value, at}, votes: {likes, dislikes}}`; the same value again changes nothing |
| `DELETE /me/votes/{team}/{game}/{clip}` | | `{vote: null, votes: {likes, dislikes}}`, also when there was no vote |
| `GET /me/votes` | `team`, `game` | `{votes: [{team, game, clip, value, at}]}`, newest first |
| `GET /clips/top` | `team`, `season` (default: the latest), `limit` (default 20; over 100 is 100) | `{season, clips: [highlight]}`: listed clips with a vote, by likes minus dislikes, then likes, then newest |

`404` for a clip that isn't in that game, and for any clip of an unlisted team; `400` for a body that isn't one of the
two; `401` / `503` as in Sign-in. The public lists are kept 5 minutes at the edge, so a new vote shows there within
5 minutes; the answer to the vote itself has the counts as they are.

An unlisted team answers `/teams/{team}`, `/teams/{team}/games`, `/games/{team}/{game}` and `/opponents/{code}` by
its slug and nothing else; its persons answer `/players/{id}` paths by id.
