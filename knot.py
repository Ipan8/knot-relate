#!/usr/bin/env python3
"""Knot — your backlog as a graph, so nothing slips through the cracks.

A connected-context companion for solo builders juggling airdrops,
bounties, hackathons and gigs. Tasks, platforms, wallets, deadlines and
tags live as ONE Relate graph (a single .rl file); every question is
answered by following the relationships, not by guessing from a flat list.

Runtime AI policy (honest): Knot uses NO paid LLM and NO API key.
`knot ask` is a deterministic intent parser: keywords -> parameterised
Cypher -> an answer that cites the exact path it traversed. The same
graph is served to any MCP agent via `relate serve` (HTTP + MCP).

Relate is used through its CLI (explicitly allowed by the hackathon
rules, section 3: "through the CLI") and through `relate serve` for
the dashboard. Python standard library only — no pip dependencies.

Usage:
  knot.py init [--db knot.rl] [--force]   Build the graph from seed data
  knot.py ask "<question>"                Ask in plain words
  knot.py blocked <task>                  What blocks this task (full chain)
  knot.py blast <wallet>                  Blast radius if a wallet is lost
  knot.py due [days]                      Due soon + what depends on each
  knot.py related <task>                  Related tasks (shared wallet/platform/tag)
  knot.py next                            What to do next (unblocked, due soon)
  knot.py stats                           Graph counts + schema
  knot.py import <tasks.csv>              Import tasks from CSV
  knot.py serve                           Start Relate HTTP/MCP + dashboard hint

Development of this tool was assisted by Muse (an AI coding agent);
that use is disclosed in README.md, per the hackathon rules.
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
from datetime import date, timedelta

VERSION = "1.0.0"
DEFAULT_DB = "knot.rl"

# ---------------------------------------------------------------- seed data
# Fictional SAMPLE data, clearly labelled. No real wallets, no real people.
PLATFORMS = ["AirDropZone", "BountyHub", "HackArena", "GigLane", "QuestBoard"]
WALLETS = [
    {"label": "hunt", "address": "0xSAMPLE00000000000000000000000000000000H1"},
    {"label": "main", "address": "0xSAMPLE00000000000000000000000000000000M1"},
    {"label": "cold", "address": "0xSAMPLE00000000000000000000000000000000C1"},
]
# name, kind, status, reward_usd, deadline, platform, wallet, tags, blocked_by
TASKS = [
    ("Nova Airdrop - Season 3 quests", "airdrop", "active", 120, "2026-12-09", "AirDropZone", "hunt", ["airdrop", "quests"], None),
    ("Nova Airdrop - claim and bridge", "airdrop", "todo", 120, "2026-12-12", "AirDropZone", "hunt", ["airdrop"], "Nova Airdrop - Season 3 quests"),
    ("BountyHub - fix auth bypass", "bounty", "active", 500, "2026-12-11", "BountyHub", "main", ["security"], None),
    ("Relate Hackathon - Knot entry", "hackathon", "active", 0, "2026-12-12", "HackArena", "main", ["hackathon", "graph"], None),
    ("Relate Hackathon - demo video", "hackathon", "todo", 0, "2026-12-09", "HackArena", "main", ["hackathon", "video"], "Relate Hackathon - Knot entry"),
    ("GigLane - edit 3 Shorts", "gig", "active", 45, "2026-12-08", "GigLane", "main", ["video"], None),
    ("QuestBoard - daily check-in streak", "airdrop", "active", 15, "2026-12-07", "QuestBoard", "hunt", ["airdrop", "streak"], None),
    ("QuestBoard - referral sprint", "airdrop", "todo", 60, "2026-12-15", "QuestBoard", "hunt", ["airdrop", "referral"], "QuestBoard - daily check-in streak"),
    ("BountyHub - triage XSS report", "bounty", "todo", 150, "2026-12-10", "BountyHub", "main", ["security"], None),
    ("HackArena - AI video contest", "hackathon", "todo", 300, "2026-12-18", "HackArena", "cold", ["hackathon", "video"], None),
    ("AirDropZone - wallet hygiene review", "airdrop", "todo", 0, "2026-12-08", "AirDropZone", "cold", ["security"], None),
    ("GigLane - thumbnail pack", "gig", "done", 20, "2026-12-05", "GigLane", "main", ["video"], None),
    ("Nova Airdrop - referral bonus", "airdrop", "todo", 40, "2026-12-20", "AirDropZone", "hunt", ["airdrop", "referral"], "Nova Airdrop - claim and bridge"),
    ("QuestBoard - season pass claim", "airdrop", "todo", 25, "2026-12-14", "QuestBoard", "hunt", ["airdrop"], "QuestBoard - daily check-in streak"),
]


# ---------------------------------------------------------------- Relate shell
def find_relate():
    for cand in ("relate", os.path.expanduser("~/.local/bin/relate")):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
        found = subprocess.run(["which", cand], capture_output=True, text=True)
        if found.returncode == 0 and found.stdout.strip():
            return found.stdout.strip()
    return "relate"


RELATE = find_relate()


def run_cypher(db, query, params=None, read_only=False):
    """Run one Cypher statement via the Relate CLI; return envelope rows."""
    cmd = [RELATE, "--database", db, "--mode", "envelope"]
    if read_only:
        cmd.append("--read-only")
    for key, value in (params or {}).items():
        cmd += ["--param", "%s=%s" % (key, json.dumps(value))]
    cmd.append(query)
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise RuntimeError(
            "Relate failed (exit %d): %s" % (proc.returncode, (proc.stderr or proc.stdout).strip()[:500])
        )
    return json.loads(proc.stdout)["rows"]


def cypher_escape(value):
    return value.replace("\\", "\\\\").replace("'", "\\'")


# ---------------------------------------------------------------- build
def build_seed_statements():
    stmts = []
    for name in PLATFORMS:
        stmts.append("CREATE (:Platform {name: '%s'})" % cypher_escape(name))
    for wallet in WALLETS:
        stmts.append(
            "CREATE (:Wallet {label: '%s', address: '%s'})"
            % (cypher_escape(wallet["label"]), cypher_escape(wallet["address"]))
        )
    for task in TASKS:
        name, kind, status, reward, deadline, platform, wallet, tags, blocked_by = task
        stmts.append(
            "CREATE (:Task {name: '%s', kind: '%s', status: '%s', reward_usd: %d, deadline: '%s'})"
            % (cypher_escape(name), kind, status, reward, deadline)
        )
    for task in TASKS:
        name, kind, status, reward, deadline, platform, wallet, tags, blocked_by = task
        stmts.append(
            "MATCH (t:Task {name: '%s'}), (p:Platform {name: '%s'}) "
            "CREATE (t)-[:ON_PLATFORM]->(p)" % (cypher_escape(name), cypher_escape(platform))
        )
        stmts.append(
            "MATCH (t:Task {name: '%s'}), (w:Wallet {label: '%s'}) "
            "CREATE (t)-[:USES_WALLET]->(w)" % (cypher_escape(name), cypher_escape(wallet))
        )
        for tag in tags:
            stmts.append(
                "MERGE (g:Tag {name: '%s'}) WITH g "
                "MATCH (t:Task {name: '%s'}) CREATE (t)-[:TAGGED]->(g)"
                % (cypher_escape(tag), cypher_escape(name))
            )
        if blocked_by:
            stmts.append(
                "MATCH (t:Task {name: '%s'}), (b:Task {name: '%s'}) "
                "CREATE (t)-[:BLOCKED_BY]->(b)" % (cypher_escape(name), cypher_escape(blocked_by))
            )
    return stmts


def cmd_init(db, force):
    if os.path.exists(db):
        if not force:
            print("Graph already exists: %s (use --force to rebuild)" % db)
            return 1
        os.remove(db)
    stmts = build_seed_statements()
    for stmt in stmts:
        run_cypher(db, stmt)
    rows = run_cypher(db, "MATCH (n) RETURN count(n) AS nodes", read_only=True)
    print("Knot graph built: %s — %d statements, %d nodes" % (db, len(stmts), rows[0]["nodes"]))
    print("Sample data: %d tasks, %d platforms, %d wallets" % (len(TASKS), len(PLATFORMS), len(WALLETS)))
    return 0


# ---------------------------------------------------------------- lookups
def all_task_names(db):
    return [r["name"] for r in run_cypher(db, "MATCH (t:Task) RETURN t.name AS name", read_only=True)]


def all_wallet_labels(db):
    return [r["label"] for r in run_cypher(db, "MATCH (w:Wallet) RETURN w.label AS label", read_only=True)]


def resolve_task(db, text):
    """Match a task by case-insensitive substring; None if no match."""
    needle = text.lower()
    best = None
    for name in all_task_names(db):
        low = name.lower()
        if needle in low or low in needle:
            if best is None or len(name) < len(best):
                best = name
    return best


def resolve_wallet(db, text):
    needle = text.lower()
    for label in all_wallet_labels(db):
        if label.lower() in needle or needle in label.lower():
            return label
    return None


# ---------------------------------------------------------------- queries
def q_blocked(db, task_name):
    rows = run_cypher(
        db,
        "MATCH p = (t:Task)-[:BLOCKED_BY*1..10]->(root:Task) "
        "WHERE t.name = $name "
        "RETURN [n IN nodes(p) | n.name] AS chain, root.name AS root_blocker, length(p) AS depth "
        "ORDER BY depth DESC LIMIT 1",
        {"name": task_name},
        read_only=True,
    )
    if not rows:
        direct = run_cypher(
            db,
            "MATCH (t:Task {name: $name}) RETURN t.status AS status, t.deadline AS deadline",
            {"name": task_name},
            read_only=True,
        )
        if not direct:
            return None
        return {"task": task_name, "chain": [task_name], "root_blocker": None,
                "status": direct[0]["status"], "deadline": direct[0]["deadline"]}
    row = rows[0]
    return {"task": task_name, "chain": row["chain"], "root_blocker": row["root_blocker"],
            "depth": row["depth"]}


def q_blast(db, wallet_label):
    direct = run_cypher(
        db,
        "MATCH (w:Wallet {label: $wallet})<-[:USES_WALLET]-(t:Task) "
        "RETURN t.name AS task, t.status AS status, t.deadline AS deadline ORDER BY t.deadline",
        {"wallet": wallet_label},
        read_only=True,
    )
    paths = run_cypher(
        db,
        "MATCH (w:Wallet {label: $wallet})<-[:USES_WALLET]-(t:Task) "
        "MATCH p = (d:Task)-[:BLOCKED_BY*1..10]->(t) "
        "RETURN d.name AS task, nodes(p)[1].name AS blocked_by, length(p) AS hops "
        "ORDER BY hops, task",
        {"wallet": wallet_label},
        read_only=True,
    )
    seen = set()
    dependents = []
    for row in paths:
        if row["task"] not in seen:
            seen.add(row["task"])
            dependents.append({"task": row["task"], "blocked_by": row["blocked_by"]})
    direct_names = {t["task"] for t in direct}
    extra = [d for d in dependents if d["task"] not in direct_names]
    return {"wallet": wallet_label, "direct": direct, "dependents": dependents,
            "total_at_risk": len(direct_names | {d["task"] for d in dependents}),
            "cascade_extra": len(extra)}


def q_due(db, days, today=None):
    today = today or date.today().isoformat()
    until = (date.fromisoformat(today) + timedelta(days=days)).isoformat()
    rows = run_cypher(
        db,
        "MATCH (t:Task)-[:ON_PLATFORM]->(p:Platform) "
        "WHERE t.deadline >= $today AND t.deadline <= $until AND t.status <> 'done' "
        "RETURN t.name AS task, t.kind AS kind, t.deadline AS deadline, "
        "t.reward_usd AS reward_usd, p.name AS platform ORDER BY t.deadline, t.name",
        {"today": today, "until": until},
        read_only=True,
    )
    for row in rows:
        deps = run_cypher(
            db,
            "MATCH (d:Task)-[:BLOCKED_BY]->(t:Task {name: $name}) "
            "RETURN d.name AS task",
            {"name": row["task"]},
            read_only=True,
        )
        row["dependents"] = [d["task"] for d in deps]
    return {"today": today, "until": until, "tasks": rows}


def q_related(db, task_name):
    rows = run_cypher(
        db,
        "MATCH (t:Task {name: $name})-[:USES_WALLET|ON_PLATFORM|TAGGED]->(x)"
        "<-[:USES_WALLET|ON_PLATFORM|TAGGED]-(o:Task) "
        "WHERE o.name <> $name "
        "RETURN o.name AS task, o.kind AS kind, o.status AS status, "
        "count(DISTINCT x) AS shared ORDER BY shared DESC, task LIMIT 10",
        {"name": task_name},
        read_only=True,
    )
    for row in rows:
        via = run_cypher(
            db,
            "MATCH (t:Task {name: $name})-[:USES_WALLET|ON_PLATFORM|TAGGED]->(x)"
            "<-[:USES_WALLET|ON_PLATFORM|TAGGED]-(o:Task {name: $other}) "
            "RETURN DISTINCT coalesce(x.name, x.label) AS via",
            {"name": task_name, "other": row["task"]},
            read_only=True,
        )
        row["shared_via"] = sorted(v["via"] for v in via)
    return {"task": task_name, "related": rows}


def q_next(db, days=14, today=None):
    today = today or date.today().isoformat()
    until = (date.fromisoformat(today) + timedelta(days=days)).isoformat()
    rows = run_cypher(
        db,
        "MATCH (t:Task) WHERE t.status <> 'done' AND t.deadline <= $until "
        "AND NOT (t)-[:BLOCKED_BY]->(:Task) "
        "RETURN t.name AS task, t.kind AS kind, t.deadline AS deadline, "
        "t.reward_usd AS reward_usd ORDER BY t.deadline, t.reward_usd DESC LIMIT 5",
        {"until": until},
        read_only=True,
    )
    return {"today": today, "until": until, "tasks": rows}


def q_stats(db):
    out = {}
    for label in ("Task", "Platform", "Wallet", "Tag"):
        rows = run_cypher(db, "MATCH (n:%s) RETURN count(n) AS c" % label, read_only=True)
        out[label.lower() + "s"] = rows[0]["c"]
    for rel in ("BLOCKED_BY", "USES_WALLET", "ON_PLATFORM", "TAGGED"):
        rows = run_cypher(db, "MATCH ()-[r:%s]->() RETURN count(r) AS c" % rel, read_only=True)
        out[rel.lower()] = rows[0]["c"]
    return out


# ---------------------------------------------------------------- answers
def fmt_blocked(result):
    if result is None:
        return "I cannot find that task in the graph."
    if result["root_blocker"] is None:
        return ("'%s' is NOT blocked by anything. (status: %s, deadline: %s)\n"
                "Path: %s" % (result["task"], result["status"], result["deadline"], " -> ".join(result["chain"])))
    chain = " -> ".join(result["chain"])
    return ("'%s' is blocked, %d step(s) deep.\nChain: %s\nRoot blocker: '%s' — finish that first."
            % (result["task"], result["depth"], chain, result["root_blocker"]))


def fmt_blast(result):
    lines = ["Wallet '%s' is used by %d task(s):" % (result["wallet"], len(result["direct"]))]
    for task in result["direct"]:
        lines.append("  - %s [%s, due %s]" % (task["task"], task["status"], task["deadline"]))
    if result["dependents"]:
        lines.append("Cascade: %d of them are also blocked by another exposed task:"
                     % len(result["dependents"]))
        for dep in result["dependents"]:
            lines.append("  - %s (blocked by %s)" % (dep["task"], dep["blocked_by"]))
        lines.append("Total distinct tasks at risk: %d." % result["total_at_risk"])
    else:
        lines.append("No other task depends on them — blast radius stops here.")
    return "\n".join(lines)


def fmt_due(result):
    lines = ["Due %s to %s: %d task(s)." % (result["today"], result["until"], len(result["tasks"]))]
    for task in result["tasks"]:
        lines.append("  - %s [%s, $%d, %s, due %s]"
                     % (task["task"], task["kind"], task["reward_usd"], task["platform"], task["deadline"]))
        for dep in task["dependents"]:
            lines.append("      blocks: %s" % dep)
    return "\n".join(lines)


def fmt_related(result):
    lines = ["Tasks related to '%s':" % result["task"]]
    for row in result["related"]:
        lines.append("  - %s [%s, %s] — shares %d connection(s): %s"
                     % (row["task"], row["kind"], row["status"], row["shared"], ", ".join(row["shared_via"])))
    if not result["related"]:
        lines.append("  (none — this task shares no wallet, platform or tag with anything else)")
    return "\n".join(lines)


def fmt_next(result):
    lines = ["Do next (unblocked, due by %s):" % result["until"]]
    for i, task in enumerate(result["tasks"], 1):
        lines.append("  %d. %s [%s, $%d, due %s]" % (i, task["task"], task["kind"], task["reward_usd"], task["deadline"]))
    if not result["tasks"]:
        lines.append("  (nothing unblocked and due soon — clear a blocker first)")
    return "\n".join(lines)


def cmd_ask(db, question, today=None):
    words = set(re.findall(r"[a-z0-9]+", question.lower()))
    text = question.lower()
    task = resolve_task(db, question)
    wallet = resolve_wallet(db, question)
    if words & {"block", "blocked", "blocking", "stuck"} or "waiting on" in text or "depends on" in text:
        if task is None:
            print("Which task? I could not match one in the graph. Try `knot.py stats` for the list.")
            return 1
        print(fmt_blocked(q_blocked(db, task)))
        return 0
    if words & {"wallet", "compromised", "compromise", "hacked", "lost", "stolen", "blast"} \
            or "breaks if" in text:
        if wallet is None:
            print("Which wallet? Known wallets: %s." % ", ".join(all_wallet_labels(db)))
            return 1
        print(fmt_blast(q_blast(db, wallet)))
        return 0
    if words & {"due", "deadline", "expiring", "expires"} or "this week" in text or "due soon" in text:
        days = 7
        print(fmt_due(q_due(db, days, today=today)))
        return 0
    if words & {"related", "similar", "connected"} or "connected to" in text or "like" in words:
        if task is None:
            print("Related to which task? I could not match one in the graph.")
            return 1
        print(fmt_related(q_related(db, task)))
        return 0
    if words & {"next", "priority", "priorities"} or "should i do" in text or "start with" in text:
        print(fmt_next(q_next(db, today=today)))
        return 0
    if words & {"many", "count", "stats", "overview"}:
        print(json.dumps(q_stats(db), indent=2))
        return 0
    print("I can answer: what blocks <task> / what breaks if wallet <x> is lost / "
          "what is due this week / what is related to <task> / what should I do next / how many tasks.")
    return 1


# ---------------------------------------------------------------- import
def cmd_import(db, csv_path):
    with open(csv_path, newline="") as handle:
        rows = list(csv.DictReader(handle))
    created = 0
    for row in rows:
        name = row["name"].strip()
        run_cypher(
            db,
            "CREATE (:Task {name: $name, kind: $kind, status: $status, "
            "reward_usd: $reward, deadline: $deadline})",
            {"name": name, "kind": row.get("kind", "task"), "status": row.get("status", "todo"),
             "reward": int(row.get("reward_usd", 0)), "deadline": row.get("deadline", "")},
        )
        created += 1
        platform = (row.get("platform") or "").strip()
        if platform:
            run_cypher(db, "MERGE (:Platform {name: $name})", {"name": platform})
            run_cypher(db, "MATCH (t:Task {name: $t}), (p:Platform {name: $p}) "
                           "CREATE (t)-[:ON_PLATFORM]->(p)", {"t": name, "p": platform})
        wallet = (row.get("wallet") or "").strip()
        if wallet:
            run_cypher(db, "MERGE (:Wallet {label: $label})", {"label": wallet})
            run_cypher(db, "MATCH (t:Task {name: $t}), (w:Wallet {label: $w}) "
                           "CREATE (t)-[:USES_WALLET]->(w)", {"t": name, "w": wallet})
        blocked_by = (row.get("blocked_by") or "").strip()
        if blocked_by:
            run_cypher(db, "MATCH (t:Task {name: $t}), (b:Task {name: $b}) "
                           "CREATE (t)-[:BLOCKED_BY]->(b)", {"t": name, "b": blocked_by})
    print("Imported %d task(s) from %s" % (created, csv_path))
    return 0


# ---------------------------------------------------------------- main
def main(argv=None):
    parser = argparse.ArgumentParser(prog="knot", description="Your backlog as a graph (Relate).")
    parser.add_argument("--db", default=DEFAULT_DB, help="Relate database file (default: knot.rl)")
    parser.add_argument("--version", action="version", version="knot " + VERSION)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Build the graph from seed data")
    p_init.add_argument("--force", action="store_true")

    p_ask = sub.add_parser("ask", help="Ask in plain words")
    p_ask.add_argument("question")
    p_ask.add_argument("--today", help="Override 'today' (YYYY-MM-DD) for due/next")

    p_blocked = sub.add_parser("blocked", help="What blocks this task")
    p_blocked.add_argument("task")
    p_blast = sub.add_parser("blast", help="Blast radius of a wallet")
    p_blast.add_argument("wallet")
    p_due = sub.add_parser("due", help="Due soon + dependents")
    p_due.add_argument("days", nargs="?", type=int, default=7)
    p_due.add_argument("--today")
    p_related = sub.add_parser("related", help="Tasks related to this one")
    p_related.add_argument("task")
    p_next = sub.add_parser("next", help="What to do next")
    p_next.add_argument("--today")
    sub.add_parser("stats", help="Graph counts")
    p_import = sub.add_parser("import", help="Import tasks from CSV")
    p_import.add_argument("csv")
    sub.add_parser("serve", help="How to start the dashboard + Relate server")

    args = parser.parse_args(argv)
    db = args.db
    try:
        if args.cmd == "init":
            return cmd_init(db, args.force)
        if not os.path.exists(db):
            print("No graph yet: run `knot.py init` first (creates %s)." % db)
            return 1
        if args.cmd == "ask":
            return cmd_ask(db, args.question, today=args.today)
        if args.cmd == "blocked":
            task = resolve_task(db, args.task) or args.task
            result = q_blocked(db, task)
            print(fmt_blocked(result))
            return 0 if result else 1
        if args.cmd == "blast":
            wallet = resolve_wallet(db, args.wallet) or args.wallet
            print(fmt_blast(q_blast(db, wallet)))
            return 0
        if args.cmd == "due":
            print(fmt_due(q_due(db, args.days, today=args.today)))
            return 0
        if args.cmd == "related":
            task = resolve_task(db, args.task) or args.task
            print(fmt_related(q_related(db, task)))
            return 0
        if args.cmd == "next":
            print(fmt_next(q_next(db, today=args.today)))
            return 0
        if args.cmd == "stats":
            print(json.dumps(q_stats(db), indent=2))
            return 0
        if args.cmd == "import":
            return cmd_import(db, args.csv)
        if args.cmd == "serve":
            print("Terminal 1: relate --database %s serve --http 7475 --origin http://127.0.0.1:8000" % db)
            print("Terminal 2: cd dashboard && python3 -m http.server 8000")
            print("Then open http://127.0.0.1:8000/ — the dashboard queries the live graph.")
            return 0
    except RuntimeError as err:
        print("Error: %s" % err, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
