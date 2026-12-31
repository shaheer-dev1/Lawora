/* Lawora Landing Page Interactions */
const API_HEALTH_URL = "https://lawora-api.onrender.com/api/v1/health";

// ---------- Theme Toggle (Warm Ivory Light default) ----------
const root = document.documentElement;
const themeToggle = document.getElementById("themeToggle");
const savedTheme = localStorage.getItem("lawora-theme");
if (savedTheme === "dark") {
  root.setAttribute("data-theme", "dark");
}
updateThemeIcon();

themeToggle?.addEventListener("click", () => {
  const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
  if (next === "dark") {
    root.setAttribute("data-theme", "dark");
  } else {
    root.removeAttribute("data-theme");
  }
  localStorage.setItem("lawora-theme", next);
  updateThemeIcon();
});

function updateThemeIcon() {
  if (!themeToggle) return;
  const isDark = root.getAttribute("data-theme") === "dark";
  themeToggle.setAttribute("aria-label", isDark ? "Switch to Light Theme" : "Switch to Dark Theme");
  themeToggle.innerHTML = isDark
    ? '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/></svg>'
    : '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/></svg>';
}

// ---------- Mobile Navigation Drawer ----------
const mobileBtn = document.getElementById("mobileMenuBtn");
const mobileDrawer = document.getElementById("mobileDrawer");
mobileBtn?.addEventListener("click", () => {
  mobileDrawer?.classList.toggle("open");
});
mobileDrawer?.querySelectorAll("a").forEach((a) => {
  a.addEventListener("click", () => mobileDrawer.classList.remove("open"));
});

// ---------- Hero Interactive Phone Screen Preview ----------
const phoneViews = {
  dashboard: `
    <div class="p-head">
      <div><div class="p-muted">Welcome back</div><div class="p-head-title">Adv. Salman Qureshi</div></div>
      <span class="p-badge">Free Tier</span>
    </div>
    <div class="p-stats">
      <div class="p-stat"><b>5</b><small>Active Cases</small></div>
      <div class="p-stat"><b>4</b><small>Hearings</small></div>
      <div class="p-stat"><b>2</b><small>Urgent</small></div>
    </div>
    <div class="p-card p-card-navy">
      <div class="p-row"><div class="p-title">Next Court Hearing</div><span class="p-badge">In 2 days</span></div>
      <div class="p-muted" style="margin-top:0.25rem;">WP-2026-412 · Lahore High Court<br/>Main Arguments — Art. 199 &amp; 10-A</div>
    </div>
    <div class="p-card">
      <div class="p-row"><div class="p-title">CS-2026-108</div><span class="p-badge p-badge-info">Civil</span></div>
      <div class="p-muted">Tariq Mahmood v. Al-Noor Developers</div>
    </div>
    <div class="p-card p-card-gold">
      <div class="p-title">Overdue Task Alert</div>
      <div class="p-muted">Verify SSP Complaint Diary #4412-SSP (Cr.Misc-2026-77)</div>
    </div>
  `,
  case: `
    <div class="p-head">
      <div><div class="p-muted">Case Detail</div><div class="p-head-title">WP-2026-412</div></div>
      <span class="p-badge p-badge-err">Urgent</span>
    </div>
    <div class="p-card">
      <div class="p-title">Bilal Textiles v. Federation of Pakistan</div>
      <div class="p-muted">Lahore High Court · Justice M. Tariq<br/>Visibility: Firm Workspace (RLS Enforced)</div>
    </div>
    <div class="p-card">
      <div class="p-row"><div class="p-title">Automatic Timeline</div><span class="p-badge p-badge-ok">3 Events</span></div>
      <div class="p-muted" style="margin-top:0.35rem;">
        • <b>PDF Uploaded:</b> LHC_Stay_Order.pdf<br/>
        • <b>Stay Granted:</b> PKR 1.5M bond<br/>
        • <b>Writ Filed:</b> Article 199 Petition
      </div>
    </div>
    <div class="p-card p-card-gold">
      <div class="p-title">ReportLab PDF Dossier Ready</div>
      <div class="p-muted">Preview pages &amp; download via 120s signed link.</div>
    </div>
  `,
  agent: `
    <div class="p-head">
      <div><div class="p-muted">AI Assistant</div><div class="p-head-title">Central Orchestrator</div></div>
      <span class="p-badge p-badge-info">HITL Safe</span>
    </div>
    <div class="p-card">
      <div class="p-muted" style="font-weight:700;color:var(--navy);">Drafting Agent + Deadline Agent</div>
      <div class="p-muted" style="margin-top:0.25rem;">"WP-2026-412 ki next hearing se pehle mujhe kya prepare karna chahiye?"</div>
    </div>
    <div class="p-card">
      <div class="p-title">Grounded Next Steps</div>
      <div class="p-muted">1. Carry attested LHC stay order.<br/>2. File Article 10-A written synopsis.<br/>3. Watch 15-min gap with Cr.Misc-2026-77.</div>
    </div>
    <div class="p-card p-card-gold">
      <div class="p-row"><div class="p-title">Proposed Task</div><span class="p-badge">Approval Needed</span></div>
      <div class="p-muted">Create task: "Print Stay Order Copy"</div>
      <div class="p-btn-row">
        <button class="p-mini-btn p-mini-approve" type="button" onclick="this.closest('.p-card').querySelector('.p-muted').textContent='✓ Approved — task saved safely to workspace.'">Approve</button>
        <button class="p-mini-btn p-mini-reject" type="button" onclick="this.closest('.p-card').querySelector('.p-muted').textContent='✕ Rejected — zero database changes made.'">Reject</button>
      </div>
    </div>
  `,
  rag: `
    <div class="p-head">
      <div><div class="p-muted">Legal Research</div><div class="p-head-title">Pakistan Hybrid RAG</div></div>
      <span class="p-badge p-badge-ok">Verified</span>
    </div>
    <div class="p-card p-card-navy">
      <div class="p-title">Query (Roman Urdu)</div>
      <div class="p-muted">"Pakistan mein contract breach ke related relevant legal provisions kya hain?"</div>
    </div>
    <div class="p-card">
      <div class="p-title">Grounded Answer</div>
      <div class="p-muted">Contract Act, 1872 Sections 39, 55, 73 &amp; 74 cover refusal, time-of-essence breach, natural loss compensation, and liquidated damages.</div>
    </div>
    <div class="p-card p-card-gold">
      <div class="p-title">Verified Source Chunks</div>
      <div class="p-muted">• Contract Act, 1872 — Section 73<br/>• Contract Act, 1872 — Section 74<br/>Fusion: pgvector + FTS (RRF k=60)</div>
    </div>
  `,
};

const phoneBody = document.getElementById("phoneBody");
const previewButtons = document.querySelectorAll(".preview-pills .pill");
function renderPhone(view) {
  if (!phoneBody || !phoneViews[view]) return;
  phoneBody.innerHTML = phoneViews[view];
}
previewButtons.forEach((btn) => {
  btn.addEventListener("click", () => {
    previewButtons.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    renderPhone(btn.dataset.view);
  });
});
renderPhone("dashboard");

// ---------- Interactive AI Safety Lab Simulator ----------
const scenarios = [
  {
    screen: "LegalResearchScreen — Hybrid RAG Active",
    badge: "Zero-Hallucination Guard",
    badgeClass: "p-badge-ok",
    query: '"Pakistan mein contract breach ke related relevant legal provisions kya hain?"',
    steps: ["1. Embed Query (768-dim)", "2. pgvector + FTS", "3. RRF Fusion (k=60)", "4. Citation Post-Check"],
    title: "Contract Act, 1872 — Grounded Response",
    body: "Retrieved chunks confirm Sections 39 (refusal to perform), 55 (time of essence), 73 (compensation for natural loss), and 74 (liquidated damages). Every citation ID is verified against stored database chunks — if no source existed, Lawora would refuse instead of guessing.",
    citations: ["Contract Act, 1872 · S. 73", "Contract Act, 1872 · S. 74", "Contract Act, 1872 · S. 55", "PK_CONTRACT_ACT_1872"],
    approval: null,
  },
  {
    screen: "DocumentDetailScreen — PyMuPDF + OCR",
    badge: "Facts vs. AI Separated",
    badgeClass: "p-badge-info",
    query: '"Is court order PDF mein kya important points, dates aur obligations hain?"',
    steps: ["1. Private Storage Fetch", "2. PyMuPDF / Tesseract OCR", "3. Cached Gemini Analysis", "4. Entity Extraction"],
    title: "LHC_Stay_Order_WP_2026_412.pdf",
    body: "Extracted Facts: PKR 4,850,000 customs demand notice dated 22-11-2026; interim stay conditioned on PKR 1,500,000 bank security within 7 days. AI Interpretation (labeled separately): Maintain surety compliance proof and review Customs parawise comments once filed.",
    citations: ["WP-2026-412", "Article 199", "Article 10-A", "PKR 1,500,000 Bond"],
    approval: null,
  },
  {
    screen: "CalendarScreen — Deadline & Conflict Agent",
    badge: "Conflict Detected",
    badgeClass: "p-badge-err",
    query: '"Meri next week ki upcoming hearings aur overdue tasks konsi hain?"',
    steps: ["1. RLS Schedule Query", "2. Overdue Task Filter", "3. Conflict Gap Check (<90m)", "4. Honest Reminder Note"],
    title: "Schedule Alert — Tight Back-to-Back Hearings",
    body: "WP-2026-412 (LHC Courtroom No. 4, 10:00) is followed just 15 minutes later by Cr.Misc-2026-77 (Sessions Court Islamabad, 10:15). Two urgent tasks remain overdue. Note: Reminders are in-app records only — no automatic WhatsApp or push notifications.",
    citations: ["WP-2026-412 · 10:00", "Cr.Misc-2026-77 · 10:15", "Gap: 15 min Warning"],
    approval: null,
  },
  {
    screen: "AiAssistantScreen — Human-in-the-Loop Gate",
    badge: "Write Paused",
    badgeClass: "",
    query: '"Mere case WP-2026-412 ke next steps batao aur follow-up task create karo."',
    steps: ["1. Central Orchestrator", "2. Case Planning Agent", "3. Proposed Action Created", "4. Awaiting Human Approval"],
    title: "AI Draft & Next Steps Ready (Review Required)",
    body: "Prepared written arguments synopsis outline citing Article 10-A & 199 with [TO BE VERIFIED] placeholders for missing annexure dates. No database record has been written yet — Lawora pauses until you explicitly confirm.",
    citations: ["AI-Generated Draft", "0 Unapproved DB Writes", "Re-checks JWT on Approve"],
    approval: {
      action: 'Proposed Action: create_task — "Finalize Article 199 Synopsis & Carry Stay Order"',
      meta: "Linked Case: WP-2026-412 · Priority: High",
    },
  },
];

const simTabs = document.querySelectorAll(".sim-tab");
const simPanel = document.getElementById("simPanel");

function renderScenario(idx) {
  const s = scenarios[idx];
  if (!simPanel || !s) return;
  const approvalHtml = s.approval
    ? `<div class="sim-approval-box">
         <div class="sim-label">Human-in-the-Loop Approval Gate</div>
         <div style="font-size:0.86rem;font-weight:700;color:var(--text);">${s.approval.action}</div>
         <div style="font-size:0.78rem;color:var(--muted);margin-top:0.18rem;">${s.approval.meta}</div>
         <div class="sim-approval-actions">
           <button type="button" class="btn btn-sm btn-primary" id="simApproveBtn">Approve &amp; Execute</button>
           <button type="button" class="btn btn-sm btn-secondary" id="simRejectBtn">Reject Action</button>
         </div>
         <div class="sim-status-msg" id="simStatusMsg" style="color:var(--gold-text);">Status: Pending your confirmation (0 database writes).</div>
       </div>`
    : "";
  simPanel.innerHTML = `
    <div class="sim-top">
      <strong style="font-size:0.88rem;color:var(--navy);">${s.screen}</strong>
      <span class="p-badge ${s.badgeClass}">${s.badge}</span>
    </div>
    <div class="sim-query-box">
      <div class="sim-label">Lawyer Request</div>
      <div>${s.query}</div>
    </div>
    <div class="sim-steps">
      ${s.steps.map((st) => `<span class="sim-step-chip">${st}</span>`).join("")}
    </div>
    <div class="sim-answer">
      <h4>${s.title}</h4>
      <p>${s.body}</p>
      <div class="sim-cite-row">
        ${s.citations.map((c) => `<span class="sim-cite">${c}</span>`).join("")}
      </div>
    </div>
    ${approvalHtml}
  `;
  const appBtn = document.getElementById("simApproveBtn");
  const rejBtn = document.getElementById("simRejectBtn");
  const msg = document.getElementById("simStatusMsg");
  appBtn?.addEventListener("click", () => {
    if (msg) {
      msg.textContent = "✓ Approved — Authorization re-verified and task saved to workspace.";
      msg.style.color = "var(--success-fg)";
    }
  });
  rejBtn?.addEventListener("click", () => {
    if (msg) {
      msg.textContent = "✕ Rejected — Cancelled safely. Zero changes written to database.";
      msg.style.color = "var(--error-fg)";
    }
  });
}

simTabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    simTabs.forEach((t) => t.classList.remove("active"));
    tab.classList.add("active");
    renderScenario(Number(tab.dataset.idx));
  });
});
renderScenario(0);

// ---------- Interactive Feature / Screen Explorer ----------
const explorerData = {
  cases: [
    { t: "My Cases & Filters", d: "Browse active cases with instant keyword search, status (open, pending, stayed, closed), and priority filters." },
    { t: "Create Case & Client Flow", d: "Link an existing client or create a new one inline while setting court details, judge, filing date, and visibility.", gold: true },
    { t: "Case Detail & Parties", d: "View petitioners, respondents, opposing counsel, and full metadata inside one organized executive screen." },
    { t: "Automatic Timeline", d: "Chronological case_events log automatically on filing, PDF upload, and hearing create/reschedule/status changes.", gold: true },
  ],
  docs: [
    { t: "Private 25 MB PDF Vault", d: "Uploads go into private Supabase Storage (case-documents) — never exposed publicly." },
    { t: "PyMuPDF + Tesseract OCR", d: "Digital text extracted instantly; scanned English PDFs fall back to Dockerized server-side OCR (up to 20 pages).", gold: true },
    { t: "Cached Gemini Analysis", d: "Structured summaries, key dates, entities, and obligations are saved so re-opens never waste API quota." },
    { t: "Facts vs. AI Interpretation", d: "Raw excerpts stay visually separated from AI notes, paired with 120-second signed download URLs.", gold: true },
  ],
  ai: [
    { t: "Central Orchestrator", d: "Routes English or Roman Urdu queries across 4 specialized agents in a bounded, safe tool loop." },
    { t: "Human-in-the-Loop Approvals", d: "Proposed tasks, reminders, or case notes pause for explicit Approve & Execute or Reject confirmation.", gold: true },
    { t: "Pakistan Hybrid RAG", d: "pgvector (768-dim) + PostgreSQL FTS merged via Reciprocal Rank Fusion (k=60) over 13 Pakistani legal sources." },
    { t: "Firm Legal PDF Import", d: "Index internal firm precedents, briefs, and judgments privately into your own workspace RAG index.", gold: true },
  ],
  schedule: [
    { t: "Monthly Hearing Calendar", d: "Clear date dots, selected-day agenda showing court hearings and due tasks, and smooth month navigation." },
    { t: "Hearings & Outcomes", d: "Schedule, adjourn, complete, or cancel hearings while logging outcomes and next hearing dates.", gold: true },
    { t: "Tasks & In-App Reminders", d: "Assign firm/case tasks, spot overdue flags clearly, and track personal in-app reminders." },
    { t: "6 ReportLab PDF Reports", d: "Generate Case Summary, Hearing Digest, Research Brief, Client Update, Firm Activity & Custom PDFs with PNG preview.", gold: true },
  ],
};

const explorerGrid = document.getElementById("explorerGrid");
const catTabs = document.querySelectorAll(".cat-tab");
function renderExplorer(key) {
  if (!explorerGrid || !explorerData[key]) return;
  explorerGrid.innerHTML = explorerData[key]
    .map(
      (item) => `<div class="explorer-card ${item.gold ? "gold-top" : ""}">
        <h4>${item.t}</h4>
        <p>${item.d}</p>
      </div>`
    )
    .join("");
}
catTabs.forEach((btn) => {
  btn.addEventListener("click", () => {
    catTabs.forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    renderExplorer(btn.dataset.cat);
  });
});
renderExplorer("cases");

// ---------- Live Render API Health Ping ----------
const pingBtn = document.getElementById("pingApiBtn");
const pingText = document.getElementById("pingApiText");
pingBtn?.addEventListener("click", async () => {
  if (!pingText) return;
  pingBtn.disabled = true;
  pingText.textContent = "Checking Render API (cold wake may take ~25–45s)...";
  const t0 = performance.now();
  try {
    const res = await fetch(API_HEALTH_URL, { mode: "cors" });
    const ms = Math.round(performance.now() - t0);
    if (res.ok) {
      const data = await res.json();
      pingText.textContent = `● Live (${data.environment || "ok"}) · ${ms} ms`;
      pingText.style.color = "var(--success-fg)";
    } else {
      pingText.textContent = `● HTTP ${res.status} (${ms} ms)`;
      pingText.style.color = "var(--error-fg)";
    }
  } catch {
    pingText.textContent = "● Unable to reach API (CORS or offline). Try opening /api/v1/health.";
    pingText.style.color = "var(--error-fg)";
  } finally {
    pingBtn.disabled = false;
  }
});

// ---------- FAQ Accordion ----------
document.querySelectorAll(".faq-item .faq-q").forEach((btn) => {
  btn.addEventListener("click", () => {
    const item = btn.closest(".faq-item");
    item?.classList.toggle("open");
  });
});
