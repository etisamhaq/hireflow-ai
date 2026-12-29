// HireFlow web app. Plain JS: the API does the work, Temporal keeps the state.

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data));
  return data;
}

const COLUMNS = [
  { title: "Screening", stages: ["applied", "screening", "awaiting_screening_review"] },
  { title: "Scheduling", stages: ["scheduling", "awaiting_slot"] },
  { title: "Interviews", stages: ["interviews", "awaiting_decision"] },
  { title: "Offer", stages: ["checks", "awaiting_offer_approval", "offer_sent", "onboarding"] },
  { title: "Closed", stages: ["hired", "rejected", "withdrawn", "no_response", "offer_declined", "onboarding_failed"] },
];
const STAGE_TEXT = {
  applied: "Applied", screening: "AI screening", awaiting_screening_review: "Waiting for review",
  scheduling: "AI scheduling", awaiting_slot: "Waiting for candidate", interviews: "Interviewing",
  awaiting_decision: "Waiting for decision", checks: "Checks running", awaiting_offer_approval: "Waiting for offer approval",
  offer_sent: "Offer sent", onboarding: "Onboarding", hired: "Hired", rejected: "Rejected", withdrawn: "Withdrawn",
  no_response: "No response", offer_declined: "Offer declined", onboarding_failed: "Onboarding failed",
};
const stageClass = (s) =>
  s === "hired" ? "final-good" : ["rejected", "withdrawn", "no_response", "offer_declined", "onboarding_failed"].includes(s)
    ? "final-bad" : s.startsWith("awaiting") || s === "offer_sent" ? "waiting" : "";

const state = { view: "jobs", jobs: [], jobId: null, person: null, drawer: null };

// ---------- views ----------

document.querySelectorAll("nav button").forEach((b) =>
  b.addEventListener("click", () => show(b.dataset.view)));

function show(view) {
  state.view = view;
  document.querySelectorAll("nav button").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
  refresh();
}

async function refresh() {
  try {
    if (state.view === "jobs") await renderJobs();
    if (state.view === "apply") await renderApply();
    if (state.view === "inbox") await renderInbox();
    if (state.view === "ops") await renderOps();
    if (state.drawer) await renderDrawer();
  } catch (err) {
    console.error(err);
  }
}
setInterval(refresh, 3000);

// ---------- jobs ----------

async function renderJobs() {
  state.jobs = await api("/api/jobs");
  if (!state.jobId && state.jobs.length) state.jobId = state.jobs[0].job_id;
  $("#job-list").innerHTML = state.jobs.map((j) => `
    <li><button data-job="${esc(j.job_id)}" class="${j.job_id === state.jobId ? "active" : ""}">
      <span>${esc(j.title)}${j.open ? "" : " (closed)"}<br><span class="hint">${esc(j.job_id)}</span></span><span class="count">${j.candidates.length}</span>
    </button></li>`).join("") || `<li class="hint">No jobs yet.</li>`;
  document.querySelectorAll("[data-job]").forEach((b) =>
    b.addEventListener("click", () => { state.jobId = b.dataset.job; renderJobs(); }));

  const job = state.jobs.find((j) => j.job_id === state.jobId);
  const main = $("#job-main");
  if (!job) return;
  if (!job.ready) {
    main.innerHTML = `<h1>${esc(job.title)}</h1><p class="waiting-box">The job agent is writing the description and the screening rubric…</p>`;
    return;
  }
  main.innerHTML = `
    <div class="job-head">
      <div>
        <h1>${esc(job.title)}</h1>
        <p>${esc(job.description)}</p>
        <div class="chips">
          <span class="chip">${esc(job.salary_min)}–${esc(job.salary_max)} ${esc(job.currency)}</span>
          <span class="chip">Recruiter: ${esc(job.recruiter)}</span>
          <span class="chip">Hiring manager: ${esc(job.hiring_manager)}</span>
          <span class="chip">Entity run #${job.generation + 1}</span>
        </div>
      </div>
      <div class="actions">
        <button class="ghost" id="import-btn" ${job.open ? "" : "disabled"}>Import sample CVs</button>
        <button class="danger" id="close-btn" ${job.open ? "" : "disabled"}>Close job</button>
      </div>
    </div>
    <details class="rubric"><summary>Screening rubric (written by the job agent)</summary>
      <ul>${job.rubric.map((r) => `<li>${esc(r)}</li>`).join("")}</ul></details>
    <div class="board">${COLUMNS.map((col) => {
      const cards = job.candidates.filter((c) => col.stages.includes(c.stage));
      return `<div class="column"><h3><span>${col.title}</span><span>${cards.length}</span></h3>
        ${cards.map((c) => `
          <button class="card" data-cand="${esc(c.candidate_id)}">
            <span class="name"><span>${esc(c.name)}</span>${c.score != null ? `<span class="score">${Math.round(c.score)}</span>` : ""}</span>
            <span class="stage ${stageClass(c.stage)}">${esc(STAGE_TEXT[c.stage] || c.stage)}</span>
          </button>`).join("")}</div>`;
    }).join("")}</div>`;
  document.querySelectorAll("[data-cand]").forEach((b) =>
    b.addEventListener("click", () => openDrawer(b.dataset.cand)));
  $("#import-btn").onclick = async () => {
    const r = await api(`/api/jobs/${job.job_id}/import-samples`, { method: "POST" });
    alert(`Bulk import started: ${r.workflow_id}`);
  };
  $("#close-btn").onclick = async () => {
    if (!confirm("Close this job? Candidates who have not been interviewed are cancelled.")) return;
    await api(`/api/jobs/${job.job_id}/close`, { method: "POST" });
    refresh();
  };
}

const jobDialog = $("#job-dialog");
$("#new-job-btn").onclick = () => jobDialog.showModal();
$("#job-cancel").onclick = () => jobDialog.close();
$("#job-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  try {
    const r = await api("/api/jobs", {
      method: "POST",
      body: { ...f, salary_min: +f.salary_min, salary_max: +f.salary_max,
        interviewers: f.interviewers.split(",").map((s) => s.trim()).filter(Boolean) },
    });
    state.jobId = r.job_id;
    jobDialog.close();
    refresh();
  } catch (err) {
    $("#job-msg").textContent = err.message;
    $("#job-msg").className = "msg error";
  }
});

// ---------- candidate drawer ----------

function openDrawer(id) {
  state.drawer = id;
  $("#drawer").hidden = false;
  renderDrawer();
}
function closeDrawer() { state.drawer = null; $("#drawer").hidden = true; }
$("#drawer-close").onclick = closeDrawer;
$("#drawer").addEventListener("click", (e) => { if (e.target.id === "drawer") closeDrawer(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });

async function renderDrawer() {
  const box = $("#drawer-content");
  if (box.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) return;
  let c;
  try { c = await api(`/api/candidates/${encodeURIComponent(state.drawer)}`); }
  catch (err) { box.innerHTML = `<p class="msg error">${esc(err.message)}</p>`; return; }
  const s = c.screening;
  const running = c.workflow_status === "RUNNING";
  box.innerHTML = `
    <h2 id="drawer-title">${esc(c.name)}</h2>
    <div class="stage ${stageClass(c.stage)}">${esc(STAGE_TEXT[c.stage] || c.stage)} · <code>${esc(c.candidate_id)}</code></div>
    ${c.waiting_for ? `<div class="waiting-box">Waiting for ${esc(c.waiting_for)}</div>` : ""}
    ${s ? `<div class="section"><h3>AI screening: <span class="score">${Math.round(s.score)}</span>/100 (${esc(s.recommendation)})</h3>
      <p>${esc(s.summary)}</p>
      <div class="row"><div><strong>Strengths</strong><ul>${s.strengths.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>
      <div><strong>Concerns</strong><ul>${s.concerns.map((x) => `<li>${esc(x)}</li>`).join("") || "<li>None noted</li>"}</ul></div></div></div>` : ""}
    ${c.slot ? `<div class="section"><h3>Interview</h3><p>${esc(c.slot.replace("T", " at "))}</p></div>` : ""}
    ${c.feedback_summary ? `<div class="section"><h3>Interview feedback (AI summary)</h3><pre class="body">${esc(c.feedback_summary)}</pre></div>` : ""}
    ${c.checks.length ? `<div class="section"><h3>Checks</h3><ul>${c.checks.map((k) =>
      `<li>${esc(k.kind)}: ${k.passed ? "passed" : "<strong>needs review</strong>"}. ${esc(k.details)}</li>`).join("")}</ul></div>` : ""}
    ${c.offer_salary ? `<div class="section"><h3>Offer</h3><p>${esc(c.offer_salary)}, starting ${esc(c.offer_start_date)}</p></div>` : ""}
    <div class="section"><h3>History</h3><ol class="timeline">${c.history.slice().reverse().map((h) =>
      `<li><time>${esc(h.at.slice(11, 19))}</time><span>${esc(h.text)}</span></li>`).join("")}</ol></div>
    <div class="section actions">
      <a class="temporal-link" target="_blank" rel="noopener" href="http://localhost:8233/namespaces/default/workflows/${encodeURIComponent(c.candidate_id)}">Open in Temporal UI</a>
      ${running ? `<button class="danger small" id="withdraw-btn">Withdraw (cancel workflow)</button>` : ""}
    </div>`;
  const w = $("#withdraw-btn");
  if (w) w.onclick = async () => {
    if (!confirm("Cancel this candidate's workflow? Bookings are cancelled and the candidate is emailed.")) return;
    await api(`/api/candidates/${encodeURIComponent(c.candidate_id)}/withdraw`, { method: "POST" });
    renderDrawer();
  };
}

// ---------- apply ----------

let samplesLoaded = false;
async function renderApply() {
  const jobs = await api("/api/jobs");
  const select = $("#apply-form select");
  const current = select.value;
  select.innerHTML = jobs.filter((j) => j.open).map((j) =>
    `<option value="${esc(j.job_id)}">${esc(j.title)}${j.ready ? "" : " (preparing)"}</option>`).join("");
  if (current) select.value = current;
  if (samplesLoaded) return;
  samplesLoaded = true;
  const samples = await api("/api/samples");
  $("#sample-list").innerHTML = samples.map((s, i) => `<button type="button" data-sample="${i}">${esc(s.file.replace(".txt", ""))}</button>`).join("");
  document.querySelectorAll("[data-sample]").forEach((b) => b.addEventListener("click", () => {
    const text = samples[+b.dataset.sample].text;
    const form = $("#apply-form");
    form.cv_text.value = text;
    form.name.value = text.split("\n")[0].trim();
    form.email.value = (text.match(/[\w.+-]+@[\w-]+\.[\w.-]+/) || [""])[0];
  }));
}

$("#apply-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = Object.fromEntries(new FormData(e.target));
  const msg = $("#apply-msg");
  try {
    const r = await api(`/api/jobs/${f.job_id}/apply`, { method: "POST", body: f });
    msg.textContent = r.duplicate
      ? `Already applied: this reached the existing workflow ${r.candidate_id} (stage: ${r.stage}).`
      : `Application received. Workflow ${r.candidate_id} started.`;
    msg.className = "msg ok";
  } catch (err) {
    msg.textContent = err.message;
    msg.className = "msg error";
  }
});

// ---------- inbox ----------

async function renderInbox() {
  const data = await api(`/api/inbox${state.person ? `?to=${encodeURIComponent(state.person)}` : ""}`);
  if (!state.person && data.people.length) { state.person = data.people[0]; return renderInbox(); }
  $("#people").innerHTML = data.people.map((p) =>
    `<li><button data-person="${esc(p)}" class="${p === state.person ? "active" : ""}">${esc(p)}</button></li>`).join("")
    || `<li class="hint">No emails yet.</li>`;
  document.querySelectorAll("[data-person]").forEach((b) =>
    b.addEventListener("click", () => { state.person = b.dataset.person; renderInbox(); }));
  const box = $("#emails");
  if (box.contains(document.activeElement) && document.activeElement.matches("input, textarea, select")) return;
  box.innerHTML = data.emails.map((m) => `
    <article class="email">
      <header><h3>${esc(m.subject)}</h3><span class="when">${esc(m.created_at.slice(11, 19))}</span></header>
      <pre class="body">${esc(m.body)}</pre>
      ${m.action ? actionHtml(m) : ""}
    </article>`).join("") || `<p class="empty">No emails.</p>`;
  bindActions(box);
}

function actionHtml(m) {
  const a = m.action;
  if (m.done) return `<div class="act done">Answered.</div>`;
  const id = esc(a.workflow_id);
  const by = esc(m.to_addr);
  switch (a.type) {
    case "review_screening":
    case "hiring_decision":
      return `<div class="act"><form class="form" data-act="${a.type}" data-wf="${id}" data-by="${by}">
        <label>Note <input name="note" placeholder="Optional"></label>
        <div class="actions"><button name="approve" value="false" class="ghost">Reject</button>
        <button name="approve" value="true">${a.type === "hiring_decision" ? "Hire" : "Move to interview"}</button></div>
        <p class="msg"></p></form></div>`;
    case "approve_offer": {
      const start = new Date(Date.now() + 30 * 864e5).toISOString().slice(0, 10);
      return `<div class="act"><form class="form" data-act="approve_offer" data-wf="${id}" data-by="${by}">
        <div class="row"><label>Salary (${esc(a.salary_min)}–${esc(a.salary_max)}) <input name="salary" type="number" value="${esc(a.salary)}"></label>
        <label>Start date <input name="start_date" type="date" value="${start}"></label></div>
        <div class="actions"><button name="approve" value="false" class="ghost">Do not make an offer</button>
        <button name="approve" value="true">Approve offer</button></div><p class="msg"></p></form></div>`;
    }
    case "choose_slot":
      return `<div class="act"><form class="form" data-act="choose_slot" data-wf="${id}">
        <div class="actions" style="justify-content:flex-start">${a.slots.map((s) =>
          `<button name="slot" value="${esc(s)}">${esc(s.replace("T", " "))}</button>`).join("")}</div>
        <label>Or ask for other times <input name="message" placeholder="e.g. Mornings next week, please"></label>
        <div class="actions"><button name="reschedule" value="true" class="ghost">Ask for other times</button></div>
        <p class="msg"></p></form></div>`;
    case "offer_reply":
      return `<div class="act"><form class="form" data-act="offer_reply" data-wf="${id}">
        <div class="row"><label>Counter-offer <input name="counter_salary" type="number" placeholder="Only for a counter-offer"></label>
        <label>Message <input name="message"></label></div>
        <div class="actions"><button name="decision" value="decline" class="ghost">Decline</button>
        <button name="decision" value="counter" class="ghost">Counter</button>
        <button name="decision" value="accept">Accept offer</button></div><p class="msg"></p></form></div>`;
    case "submit_feedback":
      return `<div class="act"><form class="form" data-act="submit_feedback" data-wf="${id}" data-by="${by}">
        <div class="row"><label>Rating <select name="rating">${[5, 4, 3, 2, 1].map((n) => `<option>${n}</option>`).join("")}</select></label>
        <label>Recommendation <select name="recommendation"><option value="hire">Hire</option><option value="no_hire">No hire</option></select></label></div>
        <label>Notes <textarea name="notes" rows="3" required minlength="5">Strong Python and API design; clear communication.</textarea></label>
        <div class="actions"><button>Submit feedback</button></div><p class="msg"></p></form></div>`;
    default:
      return "";
  }
}

function bindActions(root) {
  root.querySelectorAll("form[data-act]").forEach((form) => form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(form));
    const button = e.submitter;
    if (button && button.name) f[button.name] = button.value;
    const wf = encodeURIComponent(form.dataset.wf);
    const by = form.dataset.by;
    const msg = form.querySelector(".msg");
    const calls = {
      review_screening: () => api(`/api/candidates/${wf}/review`, { method: "POST", body: { approve: f.approve === "true", by, note: f.note || "" } }),
      hiring_decision: () => api(`/api/candidates/${wf}/decision`, { method: "POST", body: { approve: f.approve === "true", by, note: f.note || "" } }),
      approve_offer: () => api(`/api/candidates/${wf}/offer-approval`, { method: "POST", body: { approve: f.approve === "true", by, salary: +f.salary, start_date: f.start_date } }),
      choose_slot: () => api(`/api/candidates/${wf}/slot`, { method: "POST", body: f.reschedule ? { reschedule: true, message: f.message || "" } : { slot: f.slot } }),
      offer_reply: () => api(`/api/candidates/${wf}/offer-reply`, { method: "POST", body: { decision: f.decision, counter_salary: f.counter_salary ? +f.counter_salary : null, message: f.message || "" } }),
      submit_feedback: () => api(`/api/interviews/${wf}/feedback`, { method: "POST", body: { interviewer: by, rating: +f.rating, recommendation: f.recommendation, notes: f.notes } }),
    };
    try {
      await calls[form.dataset.act]();
      msg.textContent = "Sent.";
      msg.className = "msg ok";
      form.querySelectorAll("button").forEach((b) => (b.disabled = true));
      setTimeout(refresh, 800);
    } catch (err) {
      msg.textContent = err.message; // e.g. an Update validator's answer
      msg.className = "msg error";
    }
  }));
}

// ---------- ops ----------

async function renderOps() {
  const [faults, schedules, audit] = await Promise.all([api("/api/faults"), api("/api/schedules"), api("/api/audit")]);
  $("#faults").innerHTML = faults.map((f) => `<li><span><strong>${esc(f.name)}</strong><br><span class="hint">${esc(f.description)}</span></span>
    <button class="small ${f.enabled ? "danger" : "ghost"}" data-fault="${esc(f.name)}" data-on="${f.enabled}">${f.enabled ? "On" : "Off"}</button></li>`).join("");
  document.querySelectorAll("[data-fault]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/faults/${b.dataset.fault}`, { method: "POST", body: { enabled: b.dataset.on !== "true" } });
    renderOps();
  }));
  $("#schedules").innerHTML = schedules.map((s) => `<li><span><strong>${esc(s.id)}</strong><br><span class="hint">next: ${esc((s.next[0] || "-").slice(11, 19))}</span></span>
    <button class="small ghost" data-schedule="${esc(s.id)}">Run now</button></li>`).join("") || `<li class="hint">No schedules yet.</li>`;
  document.querySelectorAll("[data-schedule]").forEach((b) => b.addEventListener("click", async () => {
    await api(`/api/schedules/${b.dataset.schedule}/trigger`, { method: "POST" });
    b.textContent = "Started";
  }));
  $("#audit").innerHTML = `<tr><th>Time</th><th>Activity</th><th>Agent</th><th>Provider / model</th><th>Tokens</th><th>ms</th><th>Try</th><th>Outcome</th><th>Workflow</th></tr>` +
    audit.map((r) => `<tr><td>${esc(r.at.slice(11, 19))}</td><td>${esc(r.activity)}</td><td>${esc(r.detail?.agent || "")}</td>
      <td>${esc(r.detail?.provider ? `${r.detail.provider} / ${r.detail.model}` : "")}</td><td>${esc(r.detail?.tokens ?? "")}</td>
      <td>${esc(r.duration_ms)}</td><td>${esc(r.attempt)}</td><td class="${r.outcome === "ok" ? "" : "outcome-error"}">${esc(r.outcome)}</td>
      <td>${esc(r.workflow_id || "")}</td></tr>`).join("");
}

show("jobs");
