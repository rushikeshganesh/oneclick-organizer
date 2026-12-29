/**
 * OneClick Organizer — Cloudflare Worker + Admin Dashboard
 *
 * Routes:
 *   POST /api/waitlist        - Save early-access email to D1
 *   POST /api/track           - Privacy-friendly traffic, referrer, country & state counter
 *   POST /api/license-check   - Check if a license/device is blocked + update last_seen_at
 *   POST /api/dodo-webhook    - Auto-record Dodo Payments purchases in D1
 *   GET  /admin               - Password-protected OneClick Organizer Admin Dashboard
 *   GET  /api/admin/stats     - Dashboard metrics, graphs, geo & SEO audits
 *   POST /api/admin/seo-audit - Run on-demand SEO & performance check
 *   POST /api/admin/block     - Block a license_key, email, or device
 *   POST /api/admin/unblock   - Remove a block rule
 *   POST /api/admin/purchase  - Manually record a license/purchase
 *
 * Scheduled (Cron):
 *   Daily automated SEO & performance check stored in D1 (`seo_audits`).
 */

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
const SITE_ORIGIN = "https://oneclick-organizer.axonlabs.workers.dev";
const EXE_DOWNLOAD_URL = "https://github.com/rushikeshganesh/oneclick-organizer/releases/latest/download/OneClickOrganizer.exe";

async function sha256Hex(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

function generateOtp6() {
  const arr = new Uint32Array(1);
  crypto.getRandomValues(arr);
  return String(100000 + (arr[0] % 900000));
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

function timingSafeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) return false;
  const enc = new TextEncoder();
  const ab = enc.encode(a);
  const bb = enc.encode(b);
  if (ab.length !== bb.length) return false;
  let diff = 0;
  for (let i = 0; i < ab.length; i++) diff |= ab[i] ^ bb[i];
  return diff === 0;
}

function requireAdmin(request, env) {
  const expected = env.ADMIN_PASSWORD || "";
  const auth = request.headers.get("Authorization") || "";
  const token = auth.startsWith("Bearer ") ? auth.slice(7).trim() : "";
  if (!expected || !timingSafeEqual(token, expected)) {
    return json({ ok: false, error: "Unauthorized" }, 401);
  }
  return null;
}

function normalizeSource(ref) {
  if (!ref) return "direct";
  try {
    const host = new URL(ref).hostname.toLowerCase().replace(/^www\./, "");
    if (!host || host.includes("oneclick-organizer")) return "direct";
    if (host.includes("youtu")) return "youtube";
    if (host.includes("instagram") || host.includes("l.instagram")) return "instagram";
    if (host === "t.co" || host.includes("twitter") || host.includes("x.com")) return "x.com";
    if (host.includes("reddit")) return "reddit";
    if (host.includes("linkedin")) return "linkedin";
    if (host.includes("producthunt")) return "producthunt";
    if (host.includes("google")) return "google";
    return host.slice(0, 40);
  } catch {
    return "direct";
  }
}

async function runSeoAndPerfAudit(env, origin = SITE_ORIGIN) {
  const day = new Date().toISOString().slice(0, 10);
  const t0 = Date.now();
  const [homeRes, robotsRes, sitemapRes] = await Promise.all([
    env.ASSETS.fetch(new Request(`${origin}/`)),
    env.ASSETS.fetch(new Request(`${origin}/robots.txt`)),
    env.ASSETS.fetch(new Request(`${origin}/sitemap.xml`)),
  ]);
  const html = await homeRes.text();
  const ttfbMs = Math.max(1, Date.now() - t0);
  const htmlKb = Math.max(1, Math.round(new TextEncoder().encode(html).length / 1024));

  const checks = [
    ["title", /<title>[^<]{10,}<\/title>/i.test(html), 15],
    ["meta description", /<meta[^>]+name=["']description["']/i.test(html), 15],
    ["canonical", /<link[^>]+rel=["']canonical["']/i.test(html), 15],
    ["og tags", /property=["']og:title["']/i.test(html) && /property=["']og:image["']/i.test(html), 10],
    ["twitter card", /name=["']twitter:card["']/i.test(html), 10],
    ["json-ld", /application\/ld\+json/i.test(html), 15],
    ["robots.txt", robotsRes.status === 200, 10],
    ["sitemap.xml", sitemapRes.status === 200, 10],
  ];

  let score = 0;
  const missing = [];
  for (const [label, ok, pts] of checks) {
    if (ok) score += pts;
    else missing.push(label);
  }
  const notes = missing.length === 0 ? "All SEO & speed checks passed" : `Missing: ${missing.join(", ")}`;

  await env.DB.prepare(
    `INSERT INTO seo_audits (day, ttfb_ms, html_kb, seo_score, notes)
     VALUES (?, ?, ?, ?, ?)
     ON CONFLICT(day) DO UPDATE SET
       ttfb_ms = excluded.ttfb_ms,
       html_kb = excluded.html_kb,
       seo_score = excluded.seo_score,
       notes = excluded.notes,
       created_at = datetime('now')`
  )
    .bind(day, ttfbMs, htmlKb, score, notes)
    .run();

  return { day, ttfb_ms: ttfbMs, html_kb: htmlKb, seo_score: score, notes };
}

const ADMIN_HTML = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>OneClick Organizer · Admin Dashboard</title>
  <style>
    :root {
      --bg: #f6f8fd; --card: #ffffff; --alt: #eff4fc; --border: #e1e8f5;
      --text: #0f172a; --muted: #5b6b84; --brand: #2563eb; --brand2: #0ea5e9;
      --ok: #059669; --ok-bg: #ecfdf5; --danger: #dc2626; --danger-bg: #fef2f2;
    }
    * { box-sizing: border-box; }
    body { margin: 0; font-family: "Segoe UI", system-ui, sans-serif; background: var(--bg); color: var(--text); }
    .wrap { width: min(1180px, calc(100% - 2rem)); margin: 0 auto; padding: 1.5rem 0 3rem; }
    .top { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 1rem; margin-bottom: 1.5rem; }
    .top h1 { margin: 0; font-size: 1.55rem; letter-spacing: -0.02em; }
    .top small { color: var(--muted); display: block; font-size: 0.85rem; }
    .row { display: flex; gap: 0.6rem; align-items: center; flex-wrap: wrap; }
    .btn { border: 1px solid var(--border); background: var(--card); color: var(--text); font: inherit; font-size: 0.85rem; font-weight: 600; padding: 0.5rem 0.95rem; border-radius: 10px; cursor: pointer; }
    .btn-primary { background: var(--brand); color: #fff; border-color: var(--brand); }
    .btn-danger { background: var(--danger-bg); color: var(--danger); border-color: #fecaca; }
    .btn-ok { background: var(--ok-bg); color: var(--ok); border-color: #a7f3d0; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 1rem; margin-bottom: 1.4rem; }
    .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 1.15rem 1.25rem; }
    .kpi label { font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); }
    .kpi strong { display: block; font-size: 2.1rem; line-height: 1.15; margin: 0.3rem 0; }
    .kpi span { font-size: 0.82rem; color: var(--muted); }
    .grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 1.2rem; margin-bottom: 1.4rem; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 1.2rem; overflow: hidden; }
    .card h2 { margin: 0 0 0.85rem; font-size: 1.05rem; display: flex; align-items: center; justify-content: space-between; gap: 0.5rem; flex-wrap: wrap; }
    .tbl-wrap { overflow-x: auto; max-height: 300px; overflow-y: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 0.86rem; }
    th, td { text-align: left; padding: 0.55rem 0.65rem; border-bottom: 1px solid var(--border); white-space: nowrap; }
    th { font-size: 0.76rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); background: var(--alt); position: sticky; top: 0; }
    .pill { display: inline-block; padding: 0.16rem 0.55rem; border-radius: 999px; font-size: 0.74rem; font-weight: 700; }
    .pill-ok { background: var(--ok-bg); color: var(--ok); }
    .pill-bad { background: var(--danger-bg); color: var(--danger); }
    .form-row { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 0.9rem; }
    input, select { font: inherit; font-size: 0.86rem; padding: 0.5rem 0.7rem; border: 1px solid var(--border); border-radius: 9px; background: var(--card); color: var(--text); }
    .login-box { max-width: 400px; margin: 12vh auto 0; background: var(--card); border: 1px solid var(--border); border-radius: 18px; padding: 1.75rem; box-shadow: 0 18px 45px -20px rgb(15 23 42 / 0.18); }
    .login-box h1 { margin: 0 0 0.4rem; font-size: 1.35rem; }
    .login-box p { margin: 0 0 1.1rem; color: var(--muted); font-size: 0.9rem; }
    .login-box input { width: 100%; margin-bottom: 0.75rem; font-size: 16px; }
    .login-box .btn { width: 100%; padding: 0.68rem; }
    .err { color: var(--danger); font-size: 0.84rem; margin-top: 0.6rem; min-height: 1.2em; }
    .hidden { display: none !important; }
    code { font-family: Consolas, monospace; font-size: 0.82rem; background: var(--alt); padding: 0.1rem 0.35rem; border-radius: 5px; }
    .chart-box { width: 100%; min-height: 170px; display: flex; align-items: center; justify-content: center; }
    .hbar { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.5rem; font-size: 0.84rem; }
    .hbar-lbl { width: 58px; font-weight: 700; color: var(--text); overflow: hidden; text-overflow: ellipsis; }
    .hbar-track { flex: 1; height: 12px; background: var(--alt); border-radius: 999px; overflow: hidden; }
    .hbar-fill { height: 100%; background: linear-gradient(90deg, var(--brand), var(--brand2)); border-radius: 999px; }
    .hbar-val { width: 42px; text-align: right; color: var(--muted); font-weight: 600; }
    .legend { display: flex; gap: 1rem; font-size: 0.78rem; color: var(--muted); font-weight: 600; }
    .dot { display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin-right: 4px; }
  </style>
</head>
<body>
  <div id="login-view" class="login-box">
    <h1>OneClick Organizer Admin</h1>
    <p>Sign in to view waitlist signups, traffic graphs, countries/states, purchases, and SEO audits.</p>
    <form id="login-form">
      <input type="password" id="admin-pass" placeholder="Admin password" required autocomplete="current-password">
      <button type="submit" class="btn btn-primary">Sign In</button>
    </form>
    <div id="login-err" class="err"></div>
  </div>

  <div id="dash-view" class="wrap hidden">
    <div class="top">
      <div>
        <h1>OneClick Organizer · Admin Dashboard</h1>
        <small>Live Cloudflare D1 Analytics, Country/State Traffic, License Control &amp; Daily SEO Audit</small>
      </div>
      <div class="row">
        <button class="btn" id="refresh-btn">Refresh</button>
        <button class="btn" id="export-csv-btn">Export Waitlist CSV</button>
        <button class="btn" id="logout-btn">Sign Out</button>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><label>Interested (Waitlist)</label><strong id="k-waitlist">0</strong><span id="k-waitlist-today">0 today</span></div>
      <div class="kpi"><label>Total Traffic</label><strong id="k-views">0</strong><span id="k-uniques">0 unique visitors</span></div>
      <div class="kpi"><label>Purchased (Pro)</label><strong id="k-purchases">0</strong><span id="k-active-devs">0 active keys</span></div>
      <div class="kpi"><label>SEO &amp; Speed</label><strong id="k-seo">—</strong><span id="k-perf">Run check to measure</span></div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>
          Daily Traffic (Last 14 Days)
          <span class="legend">
            <span><span class="dot" style="background:var(--brand)"></span>Views</span>
            <span><span class="dot" style="background:var(--brand2)"></span>Uniques</span>
          </span>
        </h2>
        <div id="daily-chart" class="chart-box"></div>
      </div>

      <div class="card">
        <h2>Top Countries (Last 30 Days)</h2>
        <div id="country-chart" style="padding-top:0.25rem"></div>
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>Traffic by Country &amp; State / Region</h2>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Country</th><th>State / Region</th><th>Hits</th></tr></thead>
            <tbody id="tb-geo"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Traffic Sources (Last 14 Days)</h2>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Source</th><th>Device</th><th>Hits</th></tr></thead>
            <tbody id="tb-sources"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>
          Daily SEO &amp; Performance Audits
          <button class="btn btn-primary" id="seo-run-btn" type="button">Run Check Now</button>
        </h2>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Date</th><th>SEO Score</th><th>Speed</th><th>HTML Size</th><th>Status</th></tr></thead>
            <tbody id="tb-seo"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Block / Unblock User <small style="font-weight:400;color:var(--muted)" id="k-blocked-lbl"></small></h2>
        <form id="block-form" class="form-row">
          <select id="b-kind">
            <option value="license_key">License Key</option>
            <option value="email">Email</option>
            <option value="device">Device Name</option>
          </select>
          <input id="b-value" placeholder="Key, email, or PC name" required style="flex:1;min-width:140px">
          <input id="b-reason" placeholder="Reason (optional)" style="width:140px">
          <button type="submit" class="btn btn-danger">Block</button>
        </form>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Type</th><th>Value</th><th>Reason</th><th>Action</th></tr></thead>
            <tbody id="tb-blocked"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="grid2">
      <div class="card">
        <h2>Purchases &amp; Pro Users <small style="font-weight:400;color:var(--muted)">Webhook: <code>/api/dodo-webhook</code></small></h2>
        <form id="purchase-form" class="form-row">
          <input id="p-key" placeholder="License Key" required style="flex:1;min-width:130px">
          <input id="p-email" placeholder="Buyer Email" style="flex:1;min-width:130px">
          <input id="p-amt" value="$12" style="width:70px">
          <button type="submit" class="btn btn-primary">+ Add</button>
        </form>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Key</th><th>Email</th><th>Amount</th><th>Device / Last Seen</th><th>Status</th><th>Action</th></tr></thead>
            <tbody id="tb-purchases"></tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <h2>Interested Users &amp; Verified Emails</h2>
        <div class="tbl-wrap">
          <table>
            <thead><tr><th>Email</th><th>Status</th><th>Signed Up (UTC)</th><th>Action</th></tr></thead>
            <tbody id="tb-waitlist"></tbody>
          </table>
        </div>
      </div>
    </div>

    <div class="card">
      <h2>Free OTP Email Sender (Brevo 300/day Free or Apps Script) <small id="mailer-status" style="font-weight:400;color:var(--muted)"></small></h2>
      <form id="brevo-form" class="form-row">
        <input id="br-key" placeholder="Brevo API Key (xkeysib-...)" required style="flex:2;min-width:220px">
        <input id="br-email" placeholder="Verified Sender Email (e.g. you@gmail.com)" required style="flex:1;min-width:200px">
        <button type="submit" class="btn btn-primary">Save Brevo</button>
      </form>
      <form id="mailer-form" class="form-row">
        <input id="m-url" placeholder="Or Google Apps Script URL: https://script.google.com/macros/s/.../exec" required style="flex:2;min-width:260px">
        <input id="m-sec" placeholder="Shared secret (optional)" style="flex:1;min-width:160px">
        <button type="submit" class="btn">Save Script</button>
      </form>
      <div id="mailer-msg" style="font-size:0.84rem;color:var(--ok);"></div>
    </div>
  </div>

  <script>
    const loginView = document.getElementById("login-view");
    const dashView = document.getElementById("dash-view");
    const loginErr = document.getElementById("login-err");
    let token = sessionStorage.getItem("axon_admin_tok") || "";
    let lastWaitlist = [];

    async function api(path, opts = {}) {
      const res = await fetch(path, {
        ...opts,
        headers: {
          "Content-Type": "application/json",
          "Authorization": "Bearer " + token,
          ...(opts.headers || {}),
        },
      });
      if (res.status === 401) {
        sessionStorage.removeItem("axon_admin_tok");
        token = "";
        dashView.classList.add("hidden");
        loginView.classList.remove("hidden");
        throw new Error("Invalid password");
      }
      return res.json();
    }

    function esc(s) {
      return String(s || "").replace(/[&<>"']/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;" }[c]));
    }

    function renderDailyChart(daily) {
      const el = document.getElementById("daily-chart");
      if (!daily || !daily.length) {
        el.innerHTML = "<span style='color:var(--muted);font-size:0.86rem'>No daily traffic recorded yet.</span>";
        return;
      }
      const w = 520, h = 165, padL = 28, padB = 24, padT = 12;
      const plotW = w - padL - 10, plotH = h - padB - padT;
      const maxV = Math.max(1, ...daily.map(d => d.page_views || 0));
      const step = plotW / daily.length;
      const barW = Math.max(5, Math.min(18, step * 0.36));
      let bars = "";
      daily.forEach((d, i) => {
        const x = padL + i * step + step * 0.14;
        const vh = Math.round(((d.page_views || 0) / maxV) * plotH);
        const uh = Math.round(((d.unique_visitors || 0) / maxV) * plotH);
        bars += \`<rect x="\${x.toFixed(1)}" y="\${padT + plotH - vh}" width="\${barW}" height="\${vh}" rx="3" fill="#2563eb"><title>\${esc(d.day)}: \${d.page_views} views</title></rect>\`;
        bars += \`<rect x="\${(x + barW + 2).toFixed(1)}" y="\${padT + plotH - uh}" width="\${barW}" height="\${uh}" rx="3" fill="#0ea5e9"><title>\${esc(d.day)}: \${d.unique_visitors} unique</title></rect>\`;
        if (daily.length <= 7 || i % 2 === 0 || i === daily.length - 1) {
          bars += \`<text x="\${(x + barW).toFixed(1)}" y="\${h - 6}" text-anchor="middle" font-size="9" fill="#5b6b84">\${esc(d.day.slice(5))}</text>\`;
        }
      });
      el.innerHTML = \`<svg viewBox="0 0 \${w} \${h}" style="width:100%;height:auto;max-height:190px">
        <line x1="\${padL}" y1="\${padT + plotH}" x2="\${w - 8}" y2="\${padT + plotH}" stroke="#e1e8f5"/>
        <text x="4" y="\${padT + 8}" font-size="9" fill="#5b6b84">\${maxV}</text>
        <text x="4" y="\${padT + plotH}" font-size="9" fill="#5b6b84">0</text>
        \${bars}
      </svg>\`;
    }

    function renderCountryChart(countries) {
      const el = document.getElementById("country-chart");
      if (!countries || !countries.length) {
        el.innerHTML = "<span style='color:var(--muted);font-size:0.86rem'>No country traffic recorded yet.</span>";
        return;
      }
      const maxC = Math.max(1, ...countries.map(c => c.hits || 0));
      el.innerHTML = countries.map(c => {
        const pct = Math.max(4, Math.round(((c.hits || 0) / maxC) * 100));
        return \`<div class="hbar">
          <div class="hbar-lbl" title="\${esc(c.country)}">\${esc(c.country)}</div>
          <div class="hbar-track"><div class="hbar-fill" style="width:\${pct}%"></div></div>
          <div class="hbar-val">\${c.hits}</div>
        </div>\`;
      }).join("");
    }

    async function loadStats() {
      const d = await api("/api/admin/stats");
      document.getElementById("k-waitlist").textContent = d.counts.waitlist;
      document.getElementById("k-waitlist-today").textContent = d.counts.waitlistToday + " today";
      document.getElementById("k-views").textContent = d.counts.pageViews;
      document.getElementById("k-uniques").textContent = d.counts.uniqueVisitors + " unique · " + d.counts.viewsToday + " today";
      document.getElementById("k-purchases").textContent = d.counts.purchases;
      document.getElementById("k-active-devs").textContent = d.counts.activeLicenses + " active";
      document.getElementById("k-blocked-lbl").textContent = d.counts.blocked + " blocked";

      const latestSeo = (d.seoAudits || [])[0];
      if (latestSeo) {
        document.getElementById("k-seo").textContent = latestSeo.seo_score + "/100";
        document.getElementById("k-perf").textContent = latestSeo.ttfb_ms + " ms · " + latestSeo.html_kb + " KB (" + latestSeo.day + ")";
      }

      renderDailyChart(d.daily || []);
      renderCountryChart(d.countries || []);

      document.getElementById("tb-geo").innerHTML = (d.regions || []).map(r =>
        "<tr><td><strong>" + esc(r.country) + "</strong></td><td>" + esc(r.region) + "</td><td><strong>" + r.hits + "</strong></td></tr>"
      ).join("") || "<tr><td colspan='3'>No location traffic recorded yet.</td></tr>";

      document.getElementById("tb-seo").innerHTML = (d.seoAudits || []).map(a =>
        "<tr><td>" + esc(a.day) + "</td><td><span class='pill " + (a.seo_score >= 90 ? "pill-ok" : "pill-bad") + "'>" + a.seo_score + "/100</span></td>" +
        "<td>" + a.ttfb_ms + " ms</td><td>" + a.html_kb + " KB</td><td>" + esc(a.notes) + "</td></tr>"
      ).join("") || "<tr><td colspan='5'>No audits yet — click Run Check Now.</td></tr>";

      lastWaitlist = d.waitlist || [];
      document.getElementById("tb-waitlist").innerHTML = lastWaitlist.map(w =>
        "<tr><td>" + esc(w.email) + "</td>" +
        "<td>" + (w.verified ? "<span class='pill pill-ok'>Verified</span>" : "<span class='pill'>Waitlist</span>") + "</td>" +
        "<td>" + esc(w.created_at) + "</td>" +
        "<td><button class='btn btn-danger' onclick=\\"quickBlock('email','" + esc(w.email) + "')\\">Block</button></td></tr>"
      ).join("") || "<tr><td colspan='4'>No signups yet.</td></tr>";
      document.getElementById("mailer-status").textContent = d.mailerProvider ? ("Connected: " + d.mailerProvider) : (d.mailerConfigured ? "Connected ✅" : "Not configured yet");

      document.getElementById("tb-sources").innerHTML = (d.sources || []).map(s =>
        "<tr><td>" + esc(s.source) + "</td><td>" + esc(s.device) + "</td><td><strong>" + s.hits + "</strong></td></tr>"
      ).join("") || "<tr><td colspan='3'>No traffic recorded yet.</td></tr>";

      document.getElementById("tb-blocked").innerHTML = (d.blocked || []).map(b =>
        "<tr><td><code>" + esc(b.kind) + "</code></td><td>" + esc(b.value) + "</td><td>" + esc(b.reason) + "</td>" +
        "<td><button class='btn btn-ok' onclick=\\"unblockRule(" + b.id + ")\\">Unblock</button></td></tr>"
      ).join("") || "<tr><td colspan='4'>No blocked users.</td></tr>";

      document.getElementById("tb-purchases").innerHTML = (d.purchases || []).map(p => {
        const isBlk = p.is_blocked;
        const badge = isBlk ? "<span class='pill pill-bad'>Blocked</span>" : "<span class='pill pill-ok'>" + esc(p.status) + "</span>";
        const btn = isBlk
          ? "<button class='btn btn-ok' onclick=\\"unblockValue('license_key','" + esc(p.license_key) + "')\\">Unblock</button>"
          : "<button class='btn btn-danger' onclick=\\"quickBlock('license_key','" + esc(p.license_key) + "')\\">Block</button>";
        return "<tr><td><code>" + esc(p.license_key) + "</code></td><td>" + esc(p.customer_email || "-") + "</td><td>" + esc(p.amount_display) + "</td>" +
          "<td>" + esc(p.device_name || "-") + " " + esc(p.last_seen_at ? "(" + p.last_seen_at.slice(0,10) + ")" : "") + "</td>" +
          "<td>" + badge + "</td><td>" + btn + "</td></tr>";
      }).join("") || "<tr><td colspan='6'>No purchases recorded yet.</td></tr>";
    }

    window.quickBlock = async (kind, value) => {
      await api("/api/admin/block", { method: "POST", body: JSON.stringify({ kind, value, reason: "Blocked from dashboard" }) });
      await loadStats();
    };
    window.unblockRule = async (id) => {
      await api("/api/admin/unblock", { method: "POST", body: JSON.stringify({ id }) });
      await loadStats();
    };
    window.unblockValue = async (kind, value) => {
      await api("/api/admin/unblock", { method: "POST", body: JSON.stringify({ kind, value }) });
      await loadStats();
    };

    document.getElementById("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      loginErr.textContent = "";
      token = document.getElementById("admin-pass").value;
      try {
        await loadStats();
        sessionStorage.setItem("axon_admin_tok", token);
        loginView.classList.add("hidden");
        dashView.classList.remove("hidden");
      } catch (err) {
        loginErr.textContent = err.message || "Login failed";
      }
    });

    document.getElementById("seo-run-btn").addEventListener("click", async () => {
      await api("/api/admin/seo-audit", { method: "POST" });
      await loadStats();
    });

    document.getElementById("brevo-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const msgEl = document.getElementById("mailer-msg");
      msgEl.textContent = "Saving Brevo...";
      await api("/api/admin/mailer", {
        method: "POST",
        body: JSON.stringify({
          provider: "brevo",
          apiKey: document.getElementById("br-key").value.trim(),
          senderEmail: document.getElementById("br-email").value.trim(),
        }),
      });
      document.getElementById("br-key").value = "";
      document.getElementById("br-email").value = "";
      msgEl.textContent = "Brevo primary-inbox mailer saved!";
      await loadStats();
    });

    document.getElementById("mailer-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const msgEl = document.getElementById("mailer-msg");
      msgEl.textContent = "Saving...";
      await api("/api/admin/mailer", {
        method: "POST",
        body: JSON.stringify({
          url: document.getElementById("m-url").value.trim(),
          secret: document.getElementById("m-sec").value.trim(),
        }),
      });
      document.getElementById("m-url").value = "";
      document.getElementById("m-sec").value = "";
      msgEl.textContent = "OTP mailer saved!";
      await loadStats();
    });

    document.getElementById("block-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/admin/block", {
        method: "POST",
        body: JSON.stringify({
          kind: document.getElementById("b-kind").value,
          value: document.getElementById("b-value").value.trim(),
          reason: document.getElementById("b-reason").value.trim() || "Blocked by admin",
        }),
      });
      document.getElementById("b-value").value = "";
      document.getElementById("b-reason").value = "";
      await loadStats();
    });

    document.getElementById("purchase-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      await api("/api/admin/purchase", {
        method: "POST",
        body: JSON.stringify({
          license_key: document.getElementById("p-key").value.trim(),
          customer_email: document.getElementById("p-email").value.trim(),
          amount_display: document.getElementById("p-amt").value.trim() || "$12",
        }),
      });
      document.getElementById("p-key").value = "";
      document.getElementById("p-email").value = "";
      await loadStats();
    });

    document.getElementById("refresh-btn").addEventListener("click", loadStats);
    document.getElementById("logout-btn").addEventListener("click", () => {
      sessionStorage.removeItem("axon_admin_tok");
      token = "";
      dashView.classList.add("hidden");
      loginView.classList.remove("hidden");
    });
    document.getElementById("export-csv-btn").addEventListener("click", () => {
      const rows = [["email", "created_at"], ...lastWaitlist.map(w => [w.email, w.created_at])];
      const csv = rows.map(r => r.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(",")).join("\\n");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      a.download = "oneclick-waitlist.csv";
      a.click();
    });

    if (token) {
      loadStats().then(() => {
        loginView.classList.add("hidden");
        dashView.classList.remove("hidden");
      }).catch(() => {});
    }
  </script>
</body>
</html>`;

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(runSeoAndPerfAudit(env));
  },

  async fetch(request, env) {
    const url = new URL(request.url);

    if (url.pathname === "/api/health" && request.method === "GET") {
      return json({ ok: true, service: "oneclick-organizer" });
    }

    if (url.pathname === "/admin" && request.method === "GET") {
      return new Response(ADMIN_HTML, {
        status: 200,
        headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" },
      });
    }

    // Privacy-friendly traffic, source, country & state counter
    if (url.pathname === "/api/track" && request.method === "POST") {
      try {
        const body = await request.json().catch(() => ({}));
        const day = new Date().toISOString().slice(0, 10);
        const isUnique = body && body.isNewVisit ? 1 : 0;
        const source = normalizeSource(body && body.referrer ? String(body.referrer) : "");
        const ua = (request.headers.get("User-Agent") || "").toLowerCase();
        const device = /mobile|android|iphone|ipad/.test(ua) ? "Mobile" : "Desktop";
        const country = String(request.cf?.country || "Unknown").slice(0, 16);
        const region = String(request.cf?.region || "Unknown").slice(0, 64);

        await env.DB.batch([
          env.DB.prepare(
            `INSERT INTO traffic_daily (day, page_views, unique_visitors) VALUES (?, 1, ?)
             ON CONFLICT(day) DO UPDATE SET
               page_views = page_views + 1,
               unique_visitors = unique_visitors + excluded.unique_visitors`
          ).bind(day, isUnique),
          env.DB.prepare(
            `INSERT INTO traffic_sources (day, source, device, hits) VALUES (?, ?, ?, 1)
             ON CONFLICT(day, source, device) DO UPDATE SET hits = hits + 1`
          ).bind(day, source, device),
          env.DB.prepare(
            `INSERT INTO traffic_geo (day, country, region, hits) VALUES (?, ?, ?, 1)
             ON CONFLICT(day, country, region) DO UPDATE SET hits = hits + 1`
          ).bind(day, country, region),
        ]);
        return json({ ok: true });
      } catch {
        return json({ ok: false }, 500);
      }
    }

    if (url.pathname === "/api/waitlist" && request.method === "POST") {
      try {
        const body = await request.json().catch(() => null);
        if (!body || typeof body !== "object") return json({ ok: false, error: "Invalid request payload." }, 400);
        if (String(body.botField || "").trim()) return json({ ok: true, alreadySignedUp: false });

        const email = String(body.email || "").trim().toLowerCase();
        if (!email || email.length > 254 || !EMAIL_RE.test(email)) {
          return json({ ok: false, error: "Please enter a valid email address." }, 400);
        }

        const existing = await env.DB.prepare("SELECT id FROM waitlist WHERE email = ? LIMIT 1").bind(email).first();
        if (existing) return json({ ok: true, alreadySignedUp: true });

        await env.DB.prepare("INSERT INTO waitlist (email, source) VALUES (?, 'website')").bind(email).run();
        return json({ ok: true, alreadySignedUp: false }, 201);
      } catch {
        return json({ ok: false, error: "Could not save your email right now." }, 500);
      }
    }

    // Send 6-digit OTP via free Google Apps Script mailer
    if (url.pathname === "/api/otp/send" && request.method === "POST") {
      try {
        const body = await request.json().catch(() => null);
        const email = String(body?.email || "").trim().toLowerCase();
        if (!email || email.length > 254 || !EMAIL_RE.test(email)) {
          return json({ ok: false, error: "Please enter a valid email address." }, 400);
        }

        const [urlRow, secRow, brKeyRow, brEmailRow, prevOtp] = await env.DB.batch([
          env.DB.prepare("SELECT value FROM app_settings WHERE key = 'otp_mailer_url' LIMIT 1"),
          env.DB.prepare("SELECT value FROM app_settings WHERE key = 'otp_mailer_secret' LIMIT 1"),
          env.DB.prepare("SELECT value FROM app_settings WHERE key = 'brevo_api_key' LIMIT 1"),
          env.DB.prepare("SELECT value FROM app_settings WHERE key = 'brevo_sender_email' LIMIT 1"),
          env.DB.prepare("SELECT last_sent_at FROM email_otps WHERE email = ? LIMIT 1").bind(email),
        ]);

        const brevoKey = String(env.BREVO_API_KEY || brKeyRow.results?.[0]?.value || "").trim();
        const brevoSender = String(env.BREVO_SENDER_EMAIL || brEmailRow.results?.[0]?.value || "").trim();
        const mailerUrl = String(env.OTP_MAILER_URL || urlRow.results?.[0]?.value || "").trim();
        const mailerSecret = String(env.OTP_MAILER_SECRET || secRow.results?.[0]?.value || "").trim();
        if (!(brevoKey && brevoSender) && !mailerUrl) {
          return json({ ok: false, error: "Email verification is not configured yet. Please check back shortly." }, 503);
        }

        const now = Date.now();
        const lastSent = Number(prevOtp.results?.[0]?.last_sent_at || 0);
        if (lastSent && now - lastSent < 45000) {
          return json({ ok: false, error: "Please wait 45 seconds before requesting another code." }, 429);
        }

        const code = generateOtp6();
        const codeHash = await sha256Hex(`${email}:${code}`);
        const expiresAt = now + 10 * 60 * 1000;

        await env.DB.prepare(
          `INSERT INTO email_otps (email, code_hash, expires_at, attempts, last_sent_at)
           VALUES (?, ?, ?, 0, ?)
           ON CONFLICT(email) DO UPDATE SET
             code_hash = excluded.code_hash,
             expires_at = excluded.expires_at,
             attempts = 0,
             last_sent_at = excluded.last_sent_at`
        ).bind(email, codeHash, expiresAt, now).run();

        if (brevoKey && brevoSender) {
          const brResp = await fetch("https://api.brevo.com/v3/smtp/email", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "api-key": brevoKey,
              Accept: "application/json",
            },
            body: JSON.stringify({
              sender: { name: "OneClick Organizer", email: brevoSender },
              to: [{ email }],
              subject: "OneClick Organizer — Your verification code",
              textContent: `OneClick Organizer\n\nUse this 6-digit verification code to download OneClick Organizer for Windows (includes 3-Day Pro Trial):\n\n${code}\n\nThis code expires in 10 minutes. If you didn't request this download, you can safely ignore this email.\n\nhttps://oneclick-organizer.axonlabs.workers.dev/`,
              htmlContent: `<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f6f8fd;font-family:'Segoe UI',Arial,sans-serif;color:#0f172a;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f6f8fd;padding:32px 16px;">
  <tr><td align="center">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;background:#ffffff;border:1px solid #e1e8f5;border-radius:18px;overflow:hidden;">
      <tr><td style="background:linear-gradient(135deg,#2563eb,#0ea5e9);padding:22px 28px;color:#ffffff;">
        <table role="presentation" cellspacing="0" cellpadding="0"><tr>
          <td style="vertical-align:middle;padding-right:12px;">
            <img src="https://oneclick-organizer.axonlabs.workers.dev/assets/favicon.png" alt="OneClick Organizer" width="42" height="42" style="display:block;border-radius:10px;background:#ffffff;padding:2px;">
          </td>
          <td style="vertical-align:middle;">
            <div style="font-size:11px;font-weight:700;letter-spacing:0.08em;text-transform:uppercase;opacity:0.9;">Windows 10 &amp; 11 · 100% Offline</div>
            <div style="font-size:22px;font-weight:800;margin-top:2px;letter-spacing:-0.02em;color:#ffffff;">OneClick Organizer</div>
          </td>
        </tr></table>
      </td></tr>
      <tr><td style="padding:28px;">
        <h1 style="margin:0 0 10px;font-size:20px;color:#0f172a;">Confirm your email to download</h1>
        <p style="margin:0 0 20px;font-size:15px;line-height:1.55;color:#475569;">Enter this 6-digit verification code on the website to unlock <strong>OneClickOrganizer.exe</strong> (includes your automatic <strong>3-Day Pro Trial</strong>):</p>
        <div style="text-align:center;margin:22px 0;">
          <span style="display:inline-block;background:#eff4fc;border:1px solid #bfdbfe;border-radius:14px;padding:16px 28px;font-family:Consolas,'Courier New',monospace;font-size:34px;font-weight:800;letter-spacing:8px;color:#1d4ed8;">${code}</span>
        </div>
        <p style="margin:0 0 16px;font-size:13px;line-height:1.5;color:#64748b;">This code expires in <strong>10 minutes</strong>. If you didn't request this download, you can safely ignore this email.</p>
        <hr style="border:0;border-top:1px solid #e2e8f0;margin:20px 0 14px;">
        <p style="margin:0;font-size:12px;color:#94a3b8;">OneClick Organizer · Clean messy folders in 1 click · <a href="https://oneclick-organizer.axonlabs.workers.dev/" style="color:#2563eb;text-decoration:none;">Visit website</a></p>
      </td></tr>
    </table>
  </td></tr>
</table></body></html>`,
            }),
          });
          if (!brResp.ok) {
            return json({ ok: false, error: "Could not send verification email right now." }, 502);
          }
        } else {
          const mailResp = await fetch(mailerUrl, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ to: email, code, secret: mailerSecret }),
          });
          const mailData = await mailResp.json().catch(() => ({}));
          if (!mailResp.ok || mailData.ok !== true) {
            return json({ ok: false, error: "Could not send verification email right now." }, 502);
          }
        }

        return json({ ok: true });
      } catch {
        return json({ ok: false, error: "Could not send verification code." }, 500);
      }
    }

    // Verify 6-digit OTP -> mark email verified in D1 -> return download URL
    if (url.pathname === "/api/otp/verify" && request.method === "POST") {
      try {
        const body = await request.json().catch(() => null);
        const email = String(body?.email || "").trim().toLowerCase();
        const code = String(body?.code || "").trim();
        if (!EMAIL_RE.test(email) || !/^\d{6}$/.test(code)) {
          return json({ ok: false, error: "Enter a valid email and 6-digit code." }, 400);
        }

        const row = await env.DB.prepare(
          "SELECT code_hash, expires_at, attempts FROM email_otps WHERE email = ? LIMIT 1"
        ).bind(email).first();

        if (!row) {
          return json({ ok: false, error: "No active code found. Please request a new code." }, 400);
        }
        if (Date.now() > Number(row.expires_at)) {
          await env.DB.prepare("DELETE FROM email_otps WHERE email = ?").bind(email).run();
          return json({ ok: false, error: "Code expired. Please request a new one." }, 400);
        }
        if (Number(row.attempts) >= 5) {
          return json({ ok: false, error: "Too many wrong attempts. Please request a new code." }, 429);
        }

        const expectedHash = await sha256Hex(`${email}:${code}`);
        if (expectedHash !== row.code_hash) {
          await env.DB.prepare("UPDATE email_otps SET attempts = attempts + 1 WHERE email = ?").bind(email).run();
          return json({ ok: false, error: "Incorrect code. Please try again." }, 400);
        }

        await env.DB.batch([
          env.DB.prepare("DELETE FROM email_otps WHERE email = ?").bind(email),
          env.DB.prepare(
            `INSERT INTO waitlist (email, source, verified) VALUES (?, 'download-otp', 1)
             ON CONFLICT(email) DO UPDATE SET verified = 1`
          ).bind(email),
        ]);

        return json({ ok: true, downloadUrl: EXE_DOWNLOAD_URL });
      } catch {
        return json({ ok: false, error: "Verification failed." }, 500);
      }
    }

    if (url.pathname === "/api/license-check" && request.method === "POST") {
      try {
        const body = await request.json().catch(() => ({}));
        const key = String(body.license_key || "").trim();
        const device = String(body.device_name || "").trim();
        const email = String(body.email || "").trim().toLowerCase();

        const blk = await env.DB.prepare(
          `SELECT kind, reason FROM blocked_users
           WHERE (kind = 'license_key' AND lower(value) = lower(?))
              OR (kind = 'device' AND lower(value) = lower(?))
              OR (kind = 'email' AND lower(value) = lower(?))
           LIMIT 1`
        )
          .bind(key || "__none__", device || "__none__", email || "__none__")
          .first();

        if (blk) {
          return json({ allowed: false, reason: blk.reason || "Access suspended by administrator." });
        }

        if (key) {
          const now = new Date().toISOString();
          await env.DB.prepare(
            `UPDATE purchases SET device_name = CASE WHEN ? != '' THEN ? ELSE device_name END, last_seen_at = ?
             WHERE lower(license_key) = lower(?)`
          )
            .bind(device, device, now, key)
            .run();
        }
        return json({ allowed: true });
      } catch {
        return json({ allowed: true });
      }
    }

    if (url.pathname === "/api/dodo-webhook" && request.method === "POST") {
      try {
        const payload = await request.json().catch(() => null);
        const data = payload?.data || payload || {};
        const key = String(data.license_key || data.key || "").trim();
        const email = String(data.customer?.email || data.customer_email || "").trim().toLowerCase();
        const amtRaw = data.total_amount ?? data.amount;
        const curr = String(data.currency || "USD").toUpperCase();
        const amtDisplay = typeof amtRaw === "number" ? `${curr} ${(amtRaw / 100).toFixed(2)}` : "$12";
        if (key || email) {
          await env.DB.prepare(
            `INSERT INTO purchases (license_key, customer_email, amount_display, status)
             VALUES (?, ?, ?, 'paid')
             ON CONFLICT(license_key) DO UPDATE SET
               customer_email = COALESCE(NULLIF(excluded.customer_email, ''), purchases.customer_email),
               status = 'paid'`
          )
            .bind(key || `order_${Date.now()}`, email, amtDisplay)
            .run();
        }
        return json({ ok: true });
      } catch {
        return json({ ok: false }, 400);
      }
    }

    if (url.pathname.startsWith("/api/admin/")) {
      const denied = requireAdmin(request, env);
      if (denied) return denied;

      if (url.pathname === "/api/admin/stats" && request.method === "GET") {
        const today = new Date().toISOString().slice(0, 10);
        const [
          wlCount, wlToday, trTotals, trToday, purCount, blkCount,
          wlList, srcList, purList, blkList, dailyList, countryList, regionList, seoList
        ] = await env.DB.batch([
          env.DB.prepare("SELECT COUNT(*) AS c FROM waitlist"),
          env.DB.prepare("SELECT COUNT(*) AS c FROM waitlist WHERE created_at LIKE ?").bind(`${today}%`),
          env.DB.prepare("SELECT COALESCE(SUM(page_views),0) AS pv, COALESCE(SUM(unique_visitors),0) AS uv FROM traffic_daily"),
          env.DB.prepare("SELECT COALESCE(page_views,0) AS pv FROM traffic_daily WHERE day = ?").bind(today),
          env.DB.prepare("SELECT COUNT(*) AS c FROM purchases"),
          env.DB.prepare("SELECT COUNT(*) AS c FROM blocked_users"),
          env.DB.prepare("SELECT id, email, verified, created_at FROM waitlist ORDER BY id DESC LIMIT 200"),
          env.DB.prepare("SELECT source, device, SUM(hits) AS hits FROM traffic_sources WHERE day >= date('now','-14 day') GROUP BY source, device ORDER BY hits DESC LIMIT 30"),
          env.DB.prepare("SELECT id, license_key, customer_email, amount_display, status, device_name, last_seen_at, created_at FROM purchases ORDER BY id DESC LIMIT 200"),
          env.DB.prepare("SELECT id, kind, value, reason, created_at FROM blocked_users ORDER BY id DESC LIMIT 200"),
          env.DB.prepare("SELECT day, page_views, unique_visitors FROM traffic_daily WHERE day >= date('now','-14 day') ORDER BY day ASC"),
          env.DB.prepare("SELECT country, SUM(hits) AS hits FROM traffic_geo WHERE day >= date('now','-30 day') GROUP BY country ORDER BY hits DESC LIMIT 12"),
          env.DB.prepare("SELECT country, region, SUM(hits) AS hits FROM traffic_geo WHERE day >= date('now','-30 day') GROUP BY country, region ORDER BY hits DESC LIMIT 25"),
          env.DB.prepare("SELECT day, ttfb_ms, html_kb, seo_score, notes FROM seo_audits ORDER BY day DESC LIMIT 14"),
        ]);
        const mailerSetting = await env.DB.prepare("SELECT value FROM app_settings WHERE key = 'otp_mailer_url' LIMIT 1").first();
        const brevoSetting = await env.DB.prepare("SELECT value FROM app_settings WHERE key = 'brevo_api_key' LIMIT 1").first();

        const blockedSet = new Set(
          (blkList.results || [])
            .filter((b) => b.kind === "license_key")
            .map((b) => String(b.value).toLowerCase())
        );
        const purchases = (purList.results || []).map((p) => ({
          ...p,
          is_blocked: blockedSet.has(String(p.license_key || "").toLowerCase()),
        }));
        const activeLicenses = purchases.filter((p) => !p.is_blocked).length;

        return json({
          ok: true,
          counts: {
            waitlist: wlCount.results?.[0]?.c || 0,
            waitlistToday: wlToday.results?.[0]?.c || 0,
            pageViews: trTotals.results?.[0]?.pv || 0,
            uniqueVisitors: trTotals.results?.[0]?.uv || 0,
            viewsToday: trToday.results?.[0]?.pv || 0,
            purchases: purCount.results?.[0]?.c || 0,
            activeLicenses,
            blocked: blkCount.results?.[0]?.c || 0,
          },
          daily: dailyList.results || [],
          countries: countryList.results || [],
          regions: regionList.results || [],
          seoAudits: seoList.results || [],
          mailerConfigured: Boolean(env.BREVO_API_KEY || brevoSetting?.value || env.OTP_MAILER_URL || mailerSetting?.value),
          mailerProvider: (env.BREVO_API_KEY || brevoSetting?.value) ? "Brevo (Primary Inbox)" : ((env.OTP_MAILER_URL || mailerSetting?.value) ? "Google Apps Script" : ""),
          waitlist: wlList.results || [],
          sources: srcList.results || [],
          purchases,
          blocked: blkList.results || [],
        });
      }

      if (url.pathname === "/api/admin/seo-audit" && request.method === "POST") {
        const result = await runSeoAndPerfAudit(env, url.origin);
        return json({ ok: true, audit: result });
      }

      if (url.pathname === "/api/admin/mailer" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        if (body.provider === "brevo") {
          const apiKey = String(body.apiKey || "").trim();
          const senderEmail = String(body.senderEmail || "").trim().toLowerCase();
          if (!apiKey || !EMAIL_RE.test(senderEmail)) {
            return json({ ok: false, error: "Valid Brevo API key and sender email required." }, 400);
          }
          await env.DB.batch([
            env.DB.prepare(
              "INSERT INTO app_settings (key, value) VALUES ('brevo_api_key', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            ).bind(apiKey),
            env.DB.prepare(
              "INSERT INTO app_settings (key, value) VALUES ('brevo_sender_email', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
            ).bind(senderEmail),
          ]);
          return json({ ok: true });
        }
        const mailerUrl = String(body.url || "").trim();
        const secret = String(body.secret || "").trim();
        if (!mailerUrl.startsWith("https://")) {
          return json({ ok: false, error: "Valid HTTPS Google Apps Script URL required." }, 400);
        }
        await env.DB.batch([
          env.DB.prepare(
            "INSERT INTO app_settings (key, value) VALUES ('otp_mailer_url', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
          ).bind(mailerUrl),
          env.DB.prepare(
            "INSERT INTO app_settings (key, value) VALUES ('otp_mailer_secret', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value"
          ).bind(secret),
        ]);
        return json({ ok: true });
      }

      if (url.pathname === "/api/admin/block" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const kind = String(body.kind || "").trim();
        const value = String(body.value || "").trim();
        const reason = String(body.reason || "Blocked by admin").trim().slice(0, 120);
        if (!["license_key", "email", "device"].includes(kind) || !value) {
          return json({ ok: false, error: "Invalid block target." }, 400);
        }
        await env.DB.prepare(
          `INSERT INTO blocked_users (kind, value, reason) VALUES (?, ?, ?)
           ON CONFLICT(kind, value) DO UPDATE SET reason = excluded.reason`
        )
          .bind(kind, value, reason)
          .run();
        return json({ ok: true });
      }

      if (url.pathname === "/api/admin/unblock" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        if (body.id) {
          await env.DB.prepare("DELETE FROM blocked_users WHERE id = ?").bind(Number(body.id)).run();
        } else if (body.kind && body.value) {
          await env.DB.prepare("DELETE FROM blocked_users WHERE kind = ? AND lower(value) = lower(?)")
            .bind(String(body.kind), String(body.value))
            .run();
        }
        return json({ ok: true });
      }

      if (url.pathname === "/api/admin/purchase" && request.method === "POST") {
        const body = await request.json().catch(() => ({}));
        const key = String(body.license_key || "").trim();
        const email = String(body.customer_email || "").trim().toLowerCase();
        const amt = String(body.amount_display || "$12").trim();
        if (!key) return json({ ok: false, error: "License key required." }, 400);
        await env.DB.prepare(
          `INSERT INTO purchases (license_key, customer_email, amount_display, status)
           VALUES (?, ?, ?, 'paid')
           ON CONFLICT(license_key) DO UPDATE SET customer_email = excluded.customer_email, amount_display = excluded.amount_display`
        )
          .bind(key, email, amt)
          .run();
        return json({ ok: true });
      }

      return json({ ok: false, error: "Not found" }, 404);
    }

    return env.ASSETS.fetch(request);
  },
};
