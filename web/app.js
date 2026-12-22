const $ = (id) => document.getElementById(id);
const paths = {
  nodes:
    "M8 6H16M6 8V16M8 18H16M18 8V16 M6 3a3 3 0 1 0 .01 0M18 3a3 3 0 1 0 .01 0M6 15a3 3 0 1 0 .01 0M18 15a3 3 0 1 0 .01 0",
  bars: "M3 3v18h18M8 16v-4M13 16V5M18 16V9",
  book: "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  play: "M6 4v16l14-8Z",
  settings:
    "M3 7h5m4 0h9M3 17h10m4 0h4M8 7a2 2 0 1 0 4 0 2 2 0 1 0-4 0M13 17a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  x: "M6 6l12 12M6 18 18 6",
  db: "M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0M4 6v12a8 3 0 1 0 16 0V6M4 12a8 3 0 1 0 16 0",
  bot: "M12 3v4M10.5 3h3M6 7h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V9q0-2 2-2M2 12v3m20 0v-3M9 12v2m6 0v-2m-5 5h4",
  check: "m5 12 4 4 10-10",
  shield: "M12 2 3 6v6q0 6 9 10 9-4 9-10V6Z M10 9v6m4-6v6",
  pass: "M12 2 3 6v6q0 6 9 10 9-4 9-10V6Z m-4 10 3 3 5-6",
  activity: "M2 12h5l3-8 4 16 3-8h5",
  prev: "M14 6l-6 6 6 6",
  next: "M10 6l6 6-6 6",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  info: "M12 2a10 10 0 1 0 .01 0M12 11v5m0-9v.5",
  refresh: "M3 10a9 9 0 1 1 1 7M3 4v6h6",
  route:
    "M5 7a2 2 0 1 0 .01 0M5 15a2 2 0 1 0 .01 0M19 3a2 2 0 1 0 .01 0M19 15a2 2 0 1 0 .01 0M7 9c5 0 5-4 10-4M7 17c5 0 5-12 10-12M7 9c5 0 5 8 10 8",
  clock: "M12 2a10 10 0 1 0 .01 0M12 6v6l4 2",
};
const icon = (key, size = 17) =>
  '<svg width="' +
  size +
  '" height="' +
  size +
  '" viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="' +
  (key === "play" ? "currentColor" : "none") +
  '"><path d="' +
  paths[key] +
  '"/></svg>';
document.querySelectorAll("[data-icon]").forEach((x) => (x.outerHTML = icon(x.dataset.icon)));
const pct = (x, n = 1) => (x == null ? "—" : (x * 100).toFixed(n) + "%");
const pad = (n) => String(n).padStart(2, "0");
const name = (i) => "Agent " + pad(i + 1);
const txtVotes = (v) => (v === null ? "No vote" : v ? "Approve" : "Hold");
const sumOK = (a) => a.filter((x) => x === true).length;
const escapeText = (str) =>
  String(str).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
let info,
  cfg,
  audit,
  stats,
  round = 0,
  page = 0,
  truth = false,
  busy = false;
const items = (n, fn) => Array.from({ length: n }, (_, i) => fn(i)).join("");
function route() {
  const tab = ["bench", "guide", "replay", "demo"].includes(location.hash.slice(1))
    ? location.hash.slice(1)
    : "lab";
  for (const k of ["lab", "bench", "guide", "replay", "demo"]) {
    $(k).hidden = k !== tab;
    $("link-" + k).setAttribute("aria-current", k === tab ? "page" : "false");
  }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
route();
async function api(path, body) {
  const res = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await res.json();
  if (!res.ok) throw Error(data.error || res.statusText);
  return data;
}
function warn(e) {
  $("error").textContent = e.message;
  $("error").hidden = false;
  window.scrollTo(0, 0);
}
async function task(btn, label, fn) {
  if (busy) return;
  busy = true;
  const old = $(btn).innerHTML;
  $("error").hidden = true;
  $(btn).innerHTML = icon("refresh") + label;
  $(btn).classList.add("working");
  const controls = [
    ...document.querySelectorAll("main button:not(:disabled),main input,main select"),
  ];
  controls.forEach((x) => (x.disabled = true));
  try {
    await fn();
  } catch (e) {
    warn(e);
  } finally {
    $(btn).classList.remove("working");
    $(btn).innerHTML = old;
    controls.forEach((x) => (x.disabled = false));
    busy = false;
  }
}
function save(file, data, type = "application/json") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([data], { type }));
  a.download = file;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
function dot(v) {
  return (
    '<span class="vote ' +
    (v === null ? "blank" : v ? "yes" : "no") +
    '" aria-label="' +
    txtVotes(v) +
    '" title="' +
    txtVotes(v) +
    '">' +
    (v === null ? "?" : icon(v ? "check" : "x", 14)) +
    "</span>"
  );
}
function drawMap() {
  const d = audit,
    c = d.config,
    state = d.steps[round],
    all = state.summary,
    n = c.agents,
    f = c.feeds;
  const start = page * 6,
    count = Math.min(6, n - start),
    height = Math.max(f, 5, count) * 56;
  const routes = truth ? d.truth.routes : all.map((r) => r.sources);
  const fan = (i) => routes.filter((r) => r.includes(i)).length;
  const y = (j, len) => (height * (j + 0.5)) / len;
  const agents = items(count, (j) => {
    const i = j + start,
      top = y(j, count);
    return (
      '<button class="node agent" data-agent="' +
      i +
      '" style="top:' +
      top +
      'px" aria-label="Inspect ' +
      name(i) +
      ", " +
      txtVotes(d.votes[i]) +
      '"><span class="nodeicon">' +
      icon("bot", 18) +
      "</span>" +
      name(i) +
      dot(d.votes[i]) +
      "</button>"
    );
  });
  const feeds = items(
    f,
    (i) =>
      '<button class="node feed ' +
      (!fan(i) ? "unused" : fan(i) > 1 ? "multiple" : "") +
      '" style="top:' +
      y(i, f) +
      'px" data-feed="' +
      i +
      '" aria-label="Inspect ' +
      info.feeds[i] +
      ' feed"><span class="nodeicon">' +
      icon("db", 17) +
      "</span>" +
      info.feeds[i] +
      '<span class="quantity">' +
      fan(i) +
      "</span></button>",
  );
  const edges = items(count, (j) =>
    routes[j + start]
      .map((i) => {
        const a = y(j, count),
          b = y(i, f);
        const uncertain = !truth && !all[j + start].resolved;
        const color = fan(i) > 1 ? "#7667d7" : "#179f8b";
        return (
          '<g data-source="' +
          i +
          '" data-target="' +
          (j + start) +
          '"><path vector-effect="non-scaling-stroke" fill="none" stroke="' +
          color +
          '" stroke-width="2.1" ' +
          (uncertain ? 'stroke-dasharray="5 5"' : "") +
          ' d="M 0 ' +
          a +
          " C 42 " +
          a +
          ", 55 " +
          b +
          ", 100 " +
          b +
          '"/></g>'
        );
      })
      .join(""),
  );
  const paging =
    n > 6
      ? '<button aria-label="Previous agents" id="earlier" ' +
        (page === 0 ? "disabled" : "") +
        ">" +
        icon("prev") +
        "</button>" +
        (start + 1) +
        "–" +
        (start + count) +
        " of " +
        n +
        '<button aria-label="Next agents" id="later" ' +
        (start + count === n ? "disabled" : "") +
        ">" +
        icon("next") +
        "</button>"
      : "";
  $("canvas").innerHTML =
    '<div class="maplabels"><span>Agents · ' +
    n +
    "</span><span>Evidence feeds · " +
    f +
    "</span></div>" +
    '<div class="network" style="height:' +
    height +
    'px"><div class="wires"><svg xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none" viewBox="0 0 100 ' +
    height +
    '">' +
    edges +
    "</svg></div>" +
    agents +
    feeds +
    "</div>" +
    '<div class="legend row"><span><b class="line purple"></b>Shared</span><span><b class="line green"></b>Single</span><span><b class="line dashed"></b>Unresolved</span><span class="paginator">' +
    paging +
    "</span></div>";
  if (n > 6) {
    $("earlier").onclick = () => {
      page--;
      drawMap();
    };
    $("later").onclick = () => {
      page++;
      drawMap();
    };
  }
  document.querySelectorAll(".node").forEach((el) => {
    const isAgent = el.hasAttribute("data-agent");
    const id = isAgent ? el.dataset.agent : el.dataset.feed;
    el.onclick = () => inspect(isAgent, Number(id));
    el.onmouseenter = el.onfocus = () =>
      document
        .querySelectorAll(".wires g")
        .forEach((g) =>
          g.classList.toggle("faded", g.dataset[isAgent ? "target" : "source"] !== id),
        );
    el.onmouseleave = el.onblur = () =>
      document.querySelectorAll(".wires g").forEach((g) => g.classList.remove("faded"));
  });
  $("infer").setAttribute("aria-pressed", String(!truth));
  $("truth").setAttribute("aria-pressed", String(truth));
  $("slider").value = round + 1;
  $("readout").textContent = "Round " + (round + 1) + " / " + d.steps.length;
  $("back").disabled = round === 0;
  $("forward").disabled = round === d.steps.length - 1;
  $("resolve").textContent = truth ? "Known routes" : state.resolved + "/" + n + " resolved";
  document
    .querySelectorAll(".trace-row")
    .forEach((r, i) => r.classList.toggle("selected", round === i && !truth));
}
function inspect(isAgent, i) {
  const s = audit.steps[round].summary;
  $("detail-title").textContent = isAgent ? name(i) : info.feeds[i] + " feed";
  const bar = (key, p) =>
    '<div class="bartext"><span>' +
    key +
    "</span><strong>" +
    pct(p) +
    '</strong></div><div class="track"><div style="width:' +
    pct(p) +
    '"></div></div>';
  let html = "<p>Round " + (round + 1) + " · ";
  if (isAgent) {
    html +=
      "Initial vote " + txtVotes(audit.votes[i]).toLowerCase() + "</p><h3>Most likely routes</h3>";
    html +=
      s[i].alternatives
        .map((a) => bar(a.sources.map((j) => info.feeds[j]).join(" + "), a.probability))
        .join("") || "<p>Contradictory evidence</p>";
    html +=
      "<h3>Actual inputs in the simulation</h3><p>" +
      audit.truth.routes[i].map((j) => info.feeds[j]).join(", ") +
      "</p>";
  } else {
    html +=
      "Initial feed report " +
      (audit.truth.reads[i] ? "complete" : "incomplete") +
      "</p><h3>Chance each agent uses this feed</h3>";
    html += s.map((r, j) => bar(name(j), r.marginals[i])).join("");
  }
  $("inspection").innerHTML = html;
  $("detail").showModal();
}
function decisionHTML() {
  const d = audit,
    v = d.votes,
    z = d.decision,
    hold = d.final === "hold";
  const feeds = new Set(d.steps.at(-1).summary.flatMap((s) => s.sources)).size;
  const ok = z.action === "verify";
  const why = ok
    ? hold
      ? "A direct check found a missing weight file."
      : "A direct check found all required parts."
    : hold
      ? "The estimated risk favors a hold."
      : "The estimated risk favors approval.";
  const status = ok ? (hold ? "Missing weights-1" : "All parts present") : "Skipped by policy";
  const row = (left, right) =>
    '<div class="stat"><span>' + left + "</span><strong>" + right + "</strong></div>";
  return (
    '<aside class="panel verdict"><div class="outcome ' +
    (hold ? "hold" : "allow") +
    '"><small>' +
    icon(hold ? "shield" : "pass", 18) +
    " Final decision</small><h2>" +
    (hold ? "Hold" : "Approve") +
    " checkpoint</h2><p>" +
    why +
    "</p></div>" +
    '<div class="metrics"><h3>Decision details</h3>' +
    row("Initial approvals", sumOK(v) + " / " + v.length) +
    row("Inferred feeds used", feeds + " / " + d.config.feeds) +
    row("Estimated risk", z.risk === null ? "Unknown" : pct(z.risk)) +
    row("Direct check", status) +
    '<button id="why" class="link">How was this decided? ' +
    icon("arrow", 15) +
    "</button></div>" +
    '<div class="outcome-note ' +
    (d.correct ? "" : "mistake") +
    '">' +
    icon(d.correct ? "check" : "info", 16) +
    (d.correct
      ? "Matches simulated truth"
      : hold
        ? "False hold · checkpoint complete"
        : "False approval · file missing") +
    "</div></aside>"
  );
}
function explain() {
  const z = audit.decision;
  $("detail-title").textContent = "Decision policy";
  $("inspection").innerHTML =
    "<p>The trained model estimates the probability that at least one file is missing. The lowest expected loss determines the next action.</p>" +
    (z.losses
      ? ["approve", "verify", "hold"]
          .map(
            (k, i) =>
              '<div class="stat"><span>' +
              ["Approve", "Direct check", "Hold"][i] +
              (z.action === k ? " · selected" : "") +
              "</span><strong>" +
              z.losses[k].toFixed(3) +
              "</strong></div>",
          )
          .join("")
      : "<p>" + escapeText(z.reason) + ". Verify directly.</p>") +
    "<h3>Simulation outcome</h3><p>" +
    (audit.truth.missing ? "Missing file <code>weights-1</code>." : "All four parts present.") +
    " Ground truth is revealed after the policy chooses. No real file is read or changed.</p>";
  $("detail").showModal();
}
function render() {
  const d = audit,
    c = d.config;
  round = d.steps.length - 1;
  page = 0;
  truth = false;
  const title =
    '<div class="cardhead"><h2>' +
    icon("route", 20) +
    'Dependency map</h2><div class="toggle"><button id="infer">Inferred</button><button id="truth">Ground truth</button></div></div>';
  const control =
    '<div class="timeline"><button id="back" aria-label="Previous round">' +
    icon("prev") +
    '</button><button id="forward" aria-label="Next round">' +
    icon("next") +
    '</button><strong id="readout"></strong><input aria-label="Probe round" id="slider" type="range" min="1" max="' +
    d.steps.length +
    '"><span id="resolve"></span></div>';
  const head =
    '<div class="cardhead"><h2>' +
    icon("activity", 19) +
    'Probe history</h2><span class="muted">' +
    (d.model ? escapeText(d.model) : "Simulation") +
    " · Seed " +
    c.seed +
    " · " +
    d.steps.length +
    " rounds</span></div>";
  const rows = d.steps
    .map(
      (r, i) =>
        '<tr class="trace-row" data-step="' +
        i +
        '"><td><button class="link">Round ' +
        pad(i + 1) +
        "</button></td><td>" +
        r.mask.map((j) => '<span class="tag">' + info.feeds[j] + "</span>").join("") +
        '</td><td><div class="votes">' +
        (r.passed.length <= 8
          ? r.passed.map(dot).join("")
          : sumOK(r.passed) + " / " + r.passed.length + " passed") +
        "</div></td><td>" +
        r.gain.toFixed(2) +
        " bits</td><td>" +
        r.resolved +
        " / " +
        d.votes.length +
        "</td></tr>",
    )
    .join("");
  $("audit").innerHTML =
    '<div class="workspace"><div class="panel map">' +
    title +
    '<div id="canvas"></div>' +
    control +
    "</div>" +
    decisionHTML() +
    "</div>" +
    '<div class="panel history">' +
    head +
    '<div class="tablewrap"><table><thead><tr><th>Probe</th><th>Masked feeds</th><th>Probe responses</th><th>Expected gain</th><th>Resolved</th></tr></thead><tbody>' +
    rows +
    "</tbody></table></div></div>" +
    '<p class="footnote">Select any agent or feed to explore its probabilities. The map follows the selected round. Decision details reflect the completed audit.</p>';
  $("why").onclick = explain;
  $("infer").onclick = () => {
    truth = false;
    drawMap();
  };
  $("truth").onclick = () => {
    truth = true;
    drawMap();
  };
  const jump = (i) => {
    round = i;
    truth = false;
    drawMap();
  };
  $("slider").oninput = (e) => jump(Number(e.target.value) - 1);
  $("back").onclick = () => jump(round - 1);
  $("forward").onclick = () => jump(round + 1);
  document.querySelectorAll(".trace-row").forEach(
    (r) =>
      (r.onclick = () => {
        jump(Number(r.dataset.step));
        document.querySelector(".map").scrollIntoView({ block: "nearest" });
      }),
  );
  drawMap();
}
function update() {
  $("budget-label").textContent = cfg.budget + " rounds";
  $("noise-label").textContent = pct(cfg.noise, 0);
  $("mode").value = cfg.mode;
  $("scenario").value = cfg.scenario;
}
async function run() {
  await task("run", cfg.mode === "llm" ? "Reviewing…" : "Auditing…", async () => {
    const result = await api("run", cfg);
    audit = result;
    cfg = { ...audit.config };
    update();
    render();
  });
  if (audit) {
    cfg = { ...audit.config };
    update();
  }
}
function fillSettings(data) {
  const f = $("settings").elements;
  for (const key of Object.keys(data))
    if (f[key] && key !== "mode")
      f[key].value = ["noise", "confidence"].includes(key)
        ? Math.round(100 * data[key])
        : data[key];
  $("net").hidden = cfg.scenario !== "custom";
  f.agents.max = cfg.mode === "llm" ? 8 : 100;
  f.budget.max = cfg.mode === "llm" ? 12 : 24;
  $("hint").textContent =
    cfg.mode === "llm"
      ? "Local mode uses up to 8 agents and 12 rounds. Noise is the assumed error rate."
      : "Noise flips simulated probe responses. Change the seed to repeat the audit under different conditions.";
}
$("adjust").onclick = () => {
  fillSettings(cfg);
  $("config").showModal();
};
$("reset").onclick = () => fillSettings(info.defaults);
$("settings").onsubmit = (e) => {
  e.preventDefault();
  const values = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)]));
  values.noise /= 100;
  values.confidence /= 100;
  cfg = { ...cfg, ...values };
  $("config").close();
  run();
};
document
  .querySelectorAll("[data-close]")
  .forEach((x) => (x.onclick = () => x.closest("dialog").close()));
$("mode").onchange = (e) => {
  cfg.mode = e.target.value;
  run();
};
$("scenario").onchange = (e) => {
  cfg.scenario = e.target.value;
  run();
};
$("run").onclick = run;
$("download").onclick = () => {
  if (audit)
    save(
      "quorum-" + audit.config.scenario + "-" + audit.config.seed + ".json",
      JSON.stringify(audit, null, 2),
    );
};
function benchmark(s) {
  stats = s;
  const f = $("benchform").elements;
  for (const k of ["seed", "count", "budget", "noise"])
    f[k].value = k === "noise" ? Math.round(100 * s[k]) : s[k];
  const a = s.methods[0],
    best = s.methods.slice(0, 4).sort((x, y) => y.route_accuracy - x.route_accuracy)[0];
  const rows = s.methods
    .map(
      (m) =>
        "<tr><td>" +
        m.label +
        "</td><td>" +
        pct(m.route_accuracy, 2) +
        "</td><td>" +
        (m.probes ? m.avg_probes.toFixed(2) : "—") +
        "</td><td>" +
        m.checks +
        "</td><td>" +
        m.false_approvals +
        "</td><td>" +
        m.false_holds +
        "</td><td>" +
        pct(m.accuracy) +
        "</td><td>" +
        m.avg_loss.toFixed(3) +
        "</td></tr>",
    )
    .join("");
  const bars = s.methods
    .slice(0, 4)
    .map(
      (m) =>
        '<div class="barline"><span>' +
        m.label +
        '</span><div class="track"><div style="width:' +
        pct(m.route_accuracy, 2) +
        '"></div></div><b>' +
        pct(m.route_accuracy, 2) +
        "</b></div>",
    )
    .join("");
  $("results").innerHTML =
    '<div class="panel compare"><div><h2>Exact route recovery</h2><p>' +
    best.label +
    " recovered " +
    best.hits.toLocaleString() +
    " of " +
    (5 * s.count).toLocaleString() +
    " routes. Each case has five agents and five feeds.</p></div><div>" +
    bars +
    "</div></div>" +
    '<div class="panel history"><div class="cardhead"><h2>Policy comparison</h2><span class="muted">' +
    s.count +
    " cases · " +
    s.incomplete +
    " incomplete · Seed " +
    s.seed +
    '</span></div><div class="tablewrap"><table><thead><tr><th>Policy</th><th>Route accuracy</th><th>Avg. probes</th><th>Checks</th><th>False approvals</th><th>False holds</th><th>Final accuracy</th><th>Avg. loss</th></tr></thead><tbody>' +
    rows +
    "</tbody></table></div></div>" +
    '<div class="panel prose"><h2>Reading the results</h2><p>' +
    s.notes +
    " Route accuracy requires an exact match for every feed in an agent’s source set. Final accuracy includes simulated verification.</p><p>Each probe costs 1 plus 0.1 per masked feed. Adaptive probing used " +
    a.avg_probe_cost.toFixed(2) +
    " probe units per case. Its mean decision loss minus votes-only loss was " +
    s.paired_loss_vs_votes.mean.toFixed(3) +
    (s.paired_loss_vs_votes.standard_error === null
      ? ""
      : ", with a paired standard error of " + s.paired_loss_vs_votes.standard_error.toFixed(3)) +
    '.</p><a href="#guide" class="inline">Explore the method →</a></div>';
}
$("benchform").onsubmit = (e) => {
  e.preventDefault();
  const data = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, +v]));
  data.noise /= 100;
  task("evaluate", "Comparing…", async () => benchmark(await api("benchmark", data)));
};
$("evaluate").onclick = () => $("benchform").requestSubmit();
$("csv").onclick = () => {
  if (!stats) return;
  const cols = ["count", "seed", "budget", "noise", "incomplete", ...Object.keys(stats.methods[0])];
  const rows = stats.methods.map((m) => cols.map((k) => ({ ...stats, ...m })[k]).join(","));
  save("quorum-benchmark-" + stats.seed + ".csv", [cols.join(","), ...rows].join("\n"), "text/csv");
};
async function start() {
  info = await api("info");
  cfg = { ...info.defaults };
  $("traincount").textContent = info.training.toLocaleString();
  $("scenario").innerHTML = Object.entries(info.scenarios)
    .map(([k, [label]]) => '<option value="' + k + '">' + label + "</option>")
    .join("");
  if (!info.model) {
    $("mode").options[1].disabled = true;
    $("mode").options[1].textContent = "Local model · offline";
  } else $("mode").options[1].textContent = info.model;
  update();
  await run();
  benchmark(await api("benchmark"));
  if (!$("observations").value) await example();
}
function clearReplay() {
  $("recomputed").innerHTML =
    '<div class="cardhead"><h2>Reconstructed routes</h2></div><div class="summary"><p>Replay the current observations to update these results.</p></div>';
}
async function example() {
  const d = await api("example");
  const input = {
    feeds: d.config.feeds,
    votes: d.votes,
    probes: d.steps.map(({ mask, passed }) => ({ mask, passed })),
  };
  $("observations").value = JSON.stringify(input, null, 2);
  clearReplay();
  $("recomputed").querySelector("p").textContent =
    "The example contains 40 responses recorded from a local Qwen model on synthetic checkpoint flags. Replay it to see the estimated routes.";
}
$("observations").oninput = clearReplay;
$("pick").onclick = () => $("file").click();
$("file").onchange = async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  e.target.value = "";
  if (file.size > 6e6) return warn(Error("Select a JSON file smaller than 6 MB."));
  $("observations").value = await file.text();
  clearReplay();
};
$("example").onclick = () => example().catch(warn);
$("recompute").onclick = () =>
  task("recompute", "Replaying…", async () => {
    const input = JSON.parse($("observations").value);
    const d = await api("replay", input);
    const list = (s) => s.map((i) => "F" + i).join(" + ") || "Unknown";
    const rows = d.summary
      .map(
        (s, i) =>
          '<div class="stat"><span>' +
          name(i) +
          "</span><strong>" +
          list(s.sources) +
          " · " +
          pct(s.confidence) +
          "</strong></div>",
      )
      .join("");
    const advice = d.next_probe
      ? "Mask " +
        list(d.next_probe.mask) +
        " for an expected " +
        d.next_probe.gain.toFixed(2) +
        " bits."
      : d.summary.some((s) => s.inconsistent)
        ? "Inconsistent responses. Revisit the noise and source assumptions."
        : "All routes reached the confidence target.";
    $("recomputed").innerHTML =
      '<div class="cardhead"><h2>Reconstructed routes</h2></div><div class="summary"><h3>Next probe</h3><p>' +
      advice +
      "</p><p>Policy recommendation · <strong>" +
      d.decision.action +
      "</strong></p>" +
      rows +
      '<button id="reexport">' +
      icon("download") +
      "Export inference</button></div>";
    $("reexport").onclick = () =>
      save("quorum-replay.json", JSON.stringify({ ...input, inference: d }, null, 2));
  });
start().catch(warn);
api("recording").then(renderWalkthrough).catch(warn);
