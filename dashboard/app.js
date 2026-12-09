/* Knot dashboard — talks to a live `relate serve` HTTP Query API.
   No build step, no CDN, no external requests: only fetch() to the
   server URL in the Connect box. Auth is HTTP Basic (user + token from
   <db>.auth-token); the token lives only in this page's memory. */
"use strict";

const $ = (id) => document.getElementById(id);
const TODAY = "2026-12-05"; // demo "today" so due-soon answers are stable
const EXAMPLES = [
  "What is blocking Nova Airdrop - referral bonus?",
  "What breaks if my hunt wallet is compromised?",
  "What is due this week?",
  "What is related to Relate Hackathon - Knot entry?",
  "What should I do next?",
];

let server = "", authHeader = "";

async function query(statement, parameters) {
  const res = await fetch(server + "/db/neo4j/query/v2", {
    method: "POST",
    headers: { "Content-Type": "application/json", "Authorization": authHeader },
    body: JSON.stringify({ statement, parameters: parameters || {} }),
  });
  const body = await res.json();
  if (body.errors && body.errors.length) throw new Error(body.errors[0].message);
  const fields = body.data.fields;
  return body.data.values.map((row) => Object.fromEntries(fields.map((f, i) => [f, row[i]])));
}

async function connect() {
  server = $("server").value.replace(/\/$/, "");
  const user = $("user").value, token = $("token").value;
  if (!token) { $("connStatus").textContent = "Paste the token first (find it in knot.rl.auth-token)."; return; }
  authHeader = "Basic " + btoa(user + ":" + token);
  try {
    await query("RETURN 1 AS ok");
    $("connStatus").innerHTML = '<span class="okline">Connected to the live Relate graph.</span>';
    await refreshAll();
  } catch (e) {
    $("connStatus").innerHTML = '<span class="err">Connection failed: ' + esc(e.message) + "</span>";
  }
}

function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

async function refreshAll() {
  const stats = await query(
    "MATCH (t:Task) RETURN count(t) AS tasks " +
    "UNION ALL MATCH (p:Platform) RETURN count(p) AS tasks " +
    "UNION ALL MATCH (w:Wallet) RETURN count(w) AS tasks");
  const counts = stats.map((r) => r.tasks);
  const edges = await query("MATCH ()-[r]->() RETURN count(r) AS c");
  $("stats").innerHTML = [
    ["Tasks", counts[0]], ["Platforms", counts[1]], ["Wallets", counts[2]],
    ["Relationships", edges[0].c],
  ].map(([label, n]) => `<div class="stat"><b>${n}</b><span>${label}</span></div>`).join("");

  const tasks = await query(
    "MATCH (t:Task)-[:ON_PLATFORM]->(p:Platform), (t)-[:USES_WALLET]->(w:Wallet) " +
    "RETURN t.name AS task, t.kind AS kind, t.status AS status, t.reward_usd AS reward, " +
    "t.deadline AS deadline, p.name AS platform, w.label AS wallet ORDER BY t.deadline, t.name");
  $("tasks").querySelector("tbody").innerHTML = tasks.map((t) =>
    `<tr><td>${esc(t.task)}</td><td>${esc(t.kind)}</td>` +
    `<td><span class="pill ${t.status}">${esc(t.status)}</span></td>` +
    `<td>$${t.reward}</td><td>${esc(t.deadline)}</td><td>${esc(t.platform)}</td><td>${esc(t.wallet)}</td></tr>`).join("");

  await drawGraph();
}

const COLORS = { Task: "#7c3aed", Platform: "#0e7490", Wallet: "#b45309", Tag: "#15803d" };

async function drawGraph() {
  const svg = $("graph");
  const nodes = await query(
    "MATCH (n) RETURN id(n) AS id, labels(n)[0] AS kind, coalesce(n.name, n.label) AS name");
  const edges = await query(
    "MATCH (a)-[r]->(b) RETURN id(a) AS a, id(b) AS b, type(r) AS rel");
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  // Deterministic grid layout (no overlaps by construction): tasks in a
  // 2-column grid on the left, platforms / wallets / tags in columns right.
  const pos = {};
  const slot = (list, x0, y0, dx, dy, cols) =>
    list.forEach((n, i) => { pos[n.id] = [x0 + (i % cols) * dx, y0 + Math.floor(i / cols) * dy]; });
  slot(nodes.filter((n) => n.kind === "Task"), 110, 52, 220, 50, 2);
  slot(nodes.filter((n) => n.kind === "Platform"), 560, 60, 0, 70, 1);
  slot(nodes.filter((n) => n.kind === "Wallet"), 720, 100, 0, 110, 1);
  slot(nodes.filter((n) => n.kind === "Tag"), 860, 42, 0, 45, 1);
  let html = "";
  for (const e of edges) {
    if (!pos[e.a] || !pos[e.b]) continue;
    const [x1, y1] = pos[e.a], [x2, y2] = pos[e.b];
    const dashed = e.rel === "BLOCKED_BY" ? ' stroke-dasharray="5 4" stroke="#b91c1c"' : ' stroke="#c9c2b4"';
    html += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke-width="1.4"${dashed}/>`;
  }
  for (const n of nodes) {
    const [x, y] = pos[n.id];
    const short = n.name.length > 22 ? n.name.slice(0, 21) + "…" : n.name;
    html += `<g><circle cx="${x}" cy="${y}" r="${n.kind === "Task" ? 9 : 7}" fill="${COLORS[n.kind] || "#999"}"/>` +
      `<text x="${x + 12}" y="${y + 4}" font-size="11" fill="#444" style="paint-order:stroke;stroke:#fbf9f6;stroke-width:3px">${esc(short)}</text></g>`;
  }
  svg.innerHTML = html;
}

/* --- the same deterministic intent parser as knot.py (ask) --- */
function wordsOf(q) { return new Set(q.toLowerCase().match(/[a-z0-9]+/g) || []); }

async function ask() {
  const q = $("question").value.trim();
  if (!authHeader) { $("answer").textContent = "Connect to the graph first (section 1)."; return; }
  const words = wordsOf(q), lower = q.toLowerCase();
  $("answer").textContent = "Asking the graph…";
  $("path").innerHTML = "";
  try {
    if (words.has("block") || words.has("blocked") || words.has("blocking") || words.has("stuck") || lower.includes("waiting on")) {
      const name = await resolveTask(q);
      if (!name) throw new Error("No task matches that name.");
      const rows = await query(
        "MATCH p = (t:Task)-[:BLOCKED_BY*1..10]->(root:Task) WHERE t.name = $name " +
        "RETURN [n IN nodes(p) | n.name] AS chain, root.name AS root_blocker, length(p) AS depth ORDER BY depth DESC LIMIT 1",
        { name });
      if (!rows.length) {
        $("answer").textContent = `'${name}' is NOT blocked by anything.`;
        renderPath([name], null, true);
      } else {
        $("answer").textContent = `'${name}' is blocked, ${rows[0].depth} step(s) deep. Root blocker: '${rows[0].root_blocker}' — finish that first.`;
        renderPath(rows[0].chain, rows[0].root_blocker, true);
      }
      return;
    }
    if (words.has("wallet") || words.has("compromised") || words.has("blast") || lower.includes("breaks if")) {
      const label = ["hunt", "main", "cold"].find((w) => lower.includes(w));
      if (!label) throw new Error("Which wallet? Try hunt, main or cold.");
      const direct = await query(
        "MATCH (w:Wallet {label: $wallet})<-[:USES_WALLET]-(t:Task) " +
        "RETURN t.name AS task, t.status AS status, t.deadline AS deadline ORDER BY t.deadline",
        { wallet: label });
      const paths = await query(
        "MATCH (w:Wallet {label: $wallet})<-[:USES_WALLET]-(t:Task) " +
        "MATCH p = (d:Task)-[:BLOCKED_BY*1..10]->(t) " +
        "RETURN d.name AS task, nodes(p)[1].name AS blocked_by, length(p) AS hops ORDER BY hops, task",
        { wallet: label });
      const seen = new Set(), deps = [];
      for (const r of paths) if (!seen.has(r.task)) { seen.add(r.task); deps.push(r); }
      const total = new Set([...direct.map((d) => d.task), ...deps.map((d) => d.task)]).size;
      $("answer").textContent =
        `Wallet '${label}' is used by ${direct.length} task(s):\n` +
        direct.map((d) => `  - ${d.task} [${d.status}, due ${d.deadline}]`).join("\n") +
        (deps.length ? `\nCascade: ${deps.length} of them are also blocked by another exposed task:\n` +
          deps.map((d) => `  - ${d.task} (blocked by ${d.blocked_by})`).join("\n") +
          `\nTotal distinct tasks at risk: ${total}.` : "\nNo other task depends on them.");
      renderPath(direct.map((d) => d.task), null, false);
      return;
    }
    if (words.has("due") || words.has("deadline") || lower.includes("this week") || lower.includes("due soon")) {
      const until = addDays(TODAY, 7);
      const rows = await query(
        "MATCH (t:Task)-[:ON_PLATFORM]->(p:Platform) " +
        "WHERE t.deadline >= $today AND t.deadline <= $until AND t.status <> 'done' " +
        "RETURN t.name AS task, t.kind AS kind, t.deadline AS deadline, t.reward_usd AS reward, p.name AS platform " +
        "ORDER BY t.deadline, t.name",
        { today: TODAY, until });
      const lines = [`Due ${TODAY} to ${until}: ${rows.length} task(s).`];
      for (const r of rows) {
        const deps = await query("MATCH (d:Task)-[:BLOCKED_BY]->(t:Task {name: $name}) RETURN d.name AS task", { name: r.task });
        lines.push(`  - ${r.task} [${r.kind}, $${r.reward}, ${r.platform}, due ${r.deadline}]`);
        for (const d of deps) lines.push(`      blocks: ${d.task}`);
      }
      $("answer").textContent = lines.join("\n");
      renderPath(rows.map((r) => r.task), null, false);
      return;
    }
    if (words.has("related") || words.has("similar") || words.has("connected")) {
      const name = await resolveTask(q);
      if (!name) throw new Error("No task matches that name.");
      const rows = await query(
        "MATCH (t:Task {name: $name})-[:USES_WALLET|ON_PLATFORM|TAGGED]->(x)<-[:USES_WALLET|ON_PLATFORM|TAGGED]-(o:Task) " +
        "WHERE o.name <> $name RETURN o.name AS task, o.kind AS kind, o.status AS status, " +
        "count(DISTINCT x) AS shared ORDER BY shared DESC, task LIMIT 10",
        { name });
      const lines = [`Tasks related to '${name}':`];
      for (const r of rows) {
        const via = await query(
          "MATCH (t:Task {name: $name})-[:USES_WALLET|ON_PLATFORM|TAGGED]->(x)<-[:USES_WALLET|ON_PLATFORM|TAGGED]-(o:Task {name: $other}) " +
          "RETURN DISTINCT coalesce(x.name, x.label) AS via",
          { name, other: r.task });
        lines.push(`  - ${r.task} [${r.kind}, ${r.status}] — shares ${r.shared} connection(s): ${via.map((v) => v.via).sort().join(", ")}`);
      }
      $("answer").textContent = lines.join("\n");
      renderPath([name, ...rows.slice(0, 3).map((r) => r.task)], null, false);
      return;
    }
    if (words.has("next") || words.has("priority") || lower.includes("should i do") || lower.includes("start with")) {
      const until = addDays(TODAY, 14);
      const rows = await query(
        "MATCH (t:Task) WHERE t.status <> 'done' AND t.deadline <= $until AND NOT (t)-[:BLOCKED_BY]->(:Task) " +
        "RETURN t.name AS task, t.kind AS kind, t.deadline AS deadline, t.reward_usd AS reward " +
        "ORDER BY t.deadline, t.reward_usd DESC LIMIT 5",
        { until });
      $("answer").textContent = "Do next (unblocked, due by " + until + "):\n" +
        rows.map((r, i) => `  ${i + 1}. ${r.task} [${r.kind}, $${r.reward}, due ${r.deadline}]`).join("\n");
      renderPath(rows.map((r) => r.task), null, false);
      return;
    }
    $("answer").textContent = "I can answer: what blocks <task> / what breaks if wallet <x> is lost / what is due this week / what is related to <task> / what should I do next.";
  } catch (e) {
    $("answer").innerHTML = '<span class="err">Error: ' + esc(e.message) + "</span>";
  }
}

async function resolveTask(q) {
  const names = await query("MATCH (t:Task) RETURN t.name AS name");
  const lower = q.toLowerCase();
  let best = null;
  for (const { name } of names) {
    const low = name.toLowerCase();
    if (lower.includes(low) || low.includes(lower)) {
      if (!best || name.length < best.length) best = name;
    }
  }
  return best;
}

function renderPath(chain, root, linked) {
  // linked=true only for a real chain (blocked-by); otherwise the chips are
  // a set, and arrows between them would imply a chain that does not exist.
  $("path").innerHTML = chain.map((n, i) =>
    `<span class="node${root && n === root ? " root" : ""}">${esc(n)}</span>` +
    (linked && i < chain.length - 1 ? '<span class="arrow">→</span>' : "")).join("");
}

function addDays(iso, n) {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

$("examples").innerHTML = EXAMPLES.map((e) => `<button class="chip" type="button">${esc(e)}</button>`).join("");
$("examples").addEventListener("click", (ev) => {
  if (ev.target.classList.contains("chip")) { $("question").value = ev.target.textContent; ask(); }
});
$("connectBtn").addEventListener("click", connect);
$("askBtn").addEventListener("click", ask);
$("question").addEventListener("keydown", (ev) => { if (ev.key === "Enter") ask(); });
