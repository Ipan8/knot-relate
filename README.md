# Knot — your backlog as a graph, so nothing slips through the cracks

Built for the **Relate by Neo4j Hackathon 2026** — theme: **Context, Connected**.
An entry by Ipan8 (solo). Relate by Neo4j is the embedded graph database
that powers everything below.

## The problem

Solo builders juggle hundreds of opportunities — airdrops, bounties,
hackathons, gigs — across platforms, wallets and deadlines. A flat list
hides the connections that actually matter:

- Task A is blocked by task B, which is blocked by task C — the list
  never tells you C is the real work.
- Four tasks share one wallet — if that wallet is compromised, all four
  (plus everything that depends on them) are at risk, and the list never
  tells you either.
- A deadline slips, and five dependent tasks slip with it — silently.

## What Knot does

Knot stores your backlog as **one Relate graph** (a single file,
`knot.rl`): `Task`, `Platform`, `Wallet` and `Tag` nodes, joined by
`BLOCKED_BY`, `USES_WALLET`, `ON_PLATFORM` and `TAGGED` relationships.
Every question is answered by following the relationships — not by
guessing from a flat list — and every answer cites the exact path it
traversed.

```
$ knot ask "what is blocking Nova Airdrop - referral bonus?"
'Nova Airdrop - referral bonus' is blocked, 2 step(s) deep.
Chain: Nova Airdrop - referral bonus -> Nova Airdrop - claim and bridge
       -> Nova Airdrop - Season 3 quests
Root blocker: 'Nova Airdrop - Season 3 quests' — finish that first.

$ knot ask "what breaks if my hunt wallet is compromised?"
Wallet 'hunt' is used by 6 task(s): ...
Cascade: 4 of them are also blocked by another exposed task: ...
Total distinct tasks at risk: 6.

$ knot ask "what is due this week?"
Due 2026-12-05 to 2026-12-12: 9 task(s). ... (each with what it blocks)

$ knot ask "what is related to Relate Hackathon - Knot entry?"
Tasks related to 'Relate Hackathon - Knot entry':
  - Relate Hackathon - demo video [hackathon, todo] — shares 3 connection(s): HackArena, hackathon, main
  ...

$ knot ask "what should I do next?"
Do next (unblocked, due by 2026-12-19):
  1. QuestBoard - daily check-in streak [airdrop, $15, due 2026-12-07]
  ...
```

There is also a **web dashboard** (`dashboard/`) that asks the same
questions against the same live graph, and draws the graph itself.

## Setup (from zero)

Requires Python 3.10+ and the Relate CLI.

```bash
# 1. Install Relate (verifies release signature + SHA-256)
curl -sSfL https://relatedb.ai/install.sh | bash
relate --version          # Relate v1.5.0 (tested)

# 2. Build the sample graph (14 fictional tasks, 5 platforms, 3 wallets)
python3 knot.py init      # creates knot.rl in this directory

# 3. Ask questions (no API key, no server, no signup — the graph is local)
python3 knot.py ask "what is blocking Nova Airdrop - referral bonus?"
python3 knot.py ask "what breaks if my hunt wallet is compromised?"
python3 knot.py ask "what is due this week?" --today 2026-12-05
python3 knot.py ask "what should I do next?" --today 2026-12-05
python3 knot.py stats

# 4. Your own data (CSV columns: name,kind,status,reward_usd,deadline,platform,wallet,blocked_by)
python3 knot.py import tasks.csv
```

### Dashboard (live graph in the browser)

```bash
# Terminal 1 — serve the graph (HTTP Query API + MCP)
relate serve --database knot.rl --http 7475 --origin http://127.0.0.1:8000
# Terminal 2 — serve the dashboard page
cd dashboard && python3 -m http.server 8000
# Open http://127.0.0.1:8000/ and paste the token from knot.rl.auth-token
```

Note: one opener at a time — while `relate serve` holds `knot.rl`, run
CLI writes against a copy (`cp knot.rl /tmp/knot-copy.rl`), or stop the
server first. Reads through the dashboard keep working while it serves.

The dashboard queries the live graph with plain `fetch()` calls to
`POST /db/neo4j/query/v2`. No build step, no CDN, no external requests.

### Agents (MCP)

```bash
relate serve --database knot.rl --mcp 7476
```

Any MCP client can then ask the same questions in Cypher against the
same `knot.rl` file — Knot is the memory layer, the agent is the reader.

## What is live vs what is mocked

**Everything is live. Nothing is mocked.** The CLI shells out to the real
`relate` binary; the dashboard talks to a real `relate serve` instance
over the real graph file. The sample data is fictional and labelled as
such — replace it with `knot.py import`.

## AI use (disclosed, per the contest rules)

- **Development:** this tool was written with the assistance of Muse,
  an AI coding agent. The agent wrote the code; a human reviewed,
  tested and verified every query in this README against the live graph.
- **Runtime:** Knot uses **no LLM and no paid service**. `knot ask` is a
  deterministic intent parser: keywords → parameterised Cypher → an
  answer that cites its path. There is no API key to supply, no key
  field in setup, and no network call at runtime (other than the local
  Relate server, when you choose to run the dashboard).

## How Relate is used (for the judges)

| Relate capability | Where Knot uses it |
|---|---|
| Embedded single-file graph (`.rl`) | `knot.rl` ships in this repo — open it with `relate --database knot.rl` |
| Cypher (openCypher / Cypher 25) | Every answer is a Cypher traversal: variable-length `BLOCKED_BY*1..10` paths, `nodes(p)` path extraction, 2-hop shared-neighbour ranking, `OPTIONAL`/aggregation queries |
| CLI | `knot.py` runs every statement through the `relate` CLI with `--param` binding and `--mode envelope` |
| HTTP Query API | The dashboard POSTs to `/db/neo4j/query/v2` |
| MCP endpoint | `relate serve --mcp` exposes the same graph to MCP agents |
| Transactions / shared updates | `knot.py init` and `import` write through the CLI; serve + CLI share the store |

## Repo contents

```
knot.py            CLI (Python 3 stdlib only, no pip dependencies)
knot.rl            The sample graph (built by `knot.py init`)
dashboard/         Static dashboard (index.html + app.js, no build step)
README.md          This file
LICENSE            MIT
```

## License

MIT. Relate itself is Apache 2.0 (Neo4j, Inc.).
