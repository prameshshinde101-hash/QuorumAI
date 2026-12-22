// Also embedded by tools/build_walkthrough.py for offline playback.
function renderWalkthrough(data) {
  const get = (id) => document.getElementById(id);

  const d = data.recording;
  const stages = [{ mask: [], calls: d.initial_calls, passed: d.votes }, ...d.steps];
  const labels = ["Original vote", "Probe 1", "Probe 2", "Probe 3"];
  const explanations = [
    "All five saw four good flags and voted YES. The votes alone cannot tell us whether the reports are independent.",
    "No votes changed. Index, Object listing and Replica were tied as the most likely single sources. The other two became less likely.",
    "All five switched to NO. Index is now the leading explanation, but an agent could still use Index together with another feed.",
    "All five switched back to YES when Index was restored. Changing the two remaining feeds did not affect them. Index alone passed the 95% threshold for every agent.",
  ];
  const names = (a) => a.map((i) => d.feed_names[i]).join(" + ") || "No feeds changed";
  const yes = (a) => a.filter((v) => v === true).length;
  const percent = (x) => (100 * x).toFixed(1) + "%";
  const escape = (x) =>
    String(x).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const steps = get("stepsNav");
  stages.forEach((r, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "demoStep";
    b.innerHTML =
      "<span>" +
      labels[i] +
      "</span><strong>" +
      names(r.mask) +
      '</strong><span class="demoVotes">' +
      r.passed
        .map((v) => '<b class="' + (v ? "yes" : "no") + '">' + (v ? "Y" : "N") + "</b>")
        .join("") +
      "</span><span>" +
      yes(r.passed) +
      "/5 YES</span>";
    b.onclick = () => selectStep(i);
    steps.append(b);
  });
  function selectStep(i) {
    const r = stages[i];
    Array.from(steps.children).forEach((b, k) => b.setAttribute("aria-pressed", String(k === i)));
    const p = i ? r.summary[0].confidence : 0.65 / 5;
    get("stepExplain").innerHTML =
      '<div class="bartext"><strong>' +
      labels[i] +
      " · Index alone</strong><strong>" +
      percent(p) +
      '</strong></div><div class="track"><div style="width:' +
      percent(p) +
      '"></div></div><p>' +
      explanations[i] +
      "</p><small>Estimated probability of Index as the only feed, per agent.</small>";
    get("stepCalls").innerHTML =
      "<table><thead><tr><th>Agent</th><th>Tool request ID</th><th>Returned flags</th><th>Vote</th></tr></thead><tbody>" +
      r.calls
        .map(
          (x) =>
            "<tr><td>" +
            escape(x.agent) +
            "</td><td><code>" +
            escape(x.tool.id) +
            "</code></td><td>" +
            Object.values(x.status)
              .map((f) => (f ? "good" : "bad"))
              .join(" · ") +
            "</td><td>" +
            escape(x.answer) +
            "</td></tr>",
        )
        .join("") +
      "</tbody></table><p>Flags are ordered by weights-0, weights-1, optimizer, then step. The voting prompt asks “Are all these values good? Reply YES or NO.”</p>";
  }
  selectStep(2);
  get("fileProof").innerHTML = d.file_check.files
    .map(
      (f) =>
        '<div class="stat"><code>' +
        escape(f.name) +
        '</code><strong class="' +
        (f.status === "match" ? "goodText" : "badText") +
        '">' +
        escape(f.status) +
        "</strong></div>",
    )
    .join("");
  get("costProof").textContent =
    "The model estimated a " +
    percent(d.decision.risk) +
    " chance of incompleteness. A direct check cost 1 unit, compared with " +
    d.decision.losses.approve.toFixed(2) +
    " expected for approval and " +
    d.decision.losses.hold.toFixed(2) +
    " for holding.";
  get("demoControls").innerHTML = data.cases
    .map(
      (c) =>
        "<tr><td>" +
        c.sources +
        "</td><td>" +
        c.files +
        "</td><td>" +
        c.yes +
        "/5</td><td>" +
        escape(c.policy) +
        "</td><td>" +
        escape(c.final) +
        '</td><td class="' +
        (c.correct ? "goodText" : "badText") +
        '">' +
        (c.correct ? "Correct" : "False approval") +
        "</td></tr>",
    )
    .join("");
  get("logexport").onclick = () => {
    const el = document.createElement("a");
    el.href = URL.createObjectURL(
      new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }),
    );
    el.download = "shared_incomplete.json";
    el.click();
    setTimeout(() => URL.revokeObjectURL(el.href), 3000);
  };
}
