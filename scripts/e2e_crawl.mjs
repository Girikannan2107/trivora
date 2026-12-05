/* Browser test of every tab, for every role, against a running Echo (SAMPLE data).
   Checks: each tab opens without errors, role mapping, kept-alive tab state and scroll,
   hideable sidebar, interface language, cached sign-in on reload, sync between browser tabs,
   redirect back after sign-in, chat fork/rewind, wiki, FAQ, task queue, experiments.

   Run:  node scripts/e2e_crawl.mjs http://127.0.0.1:8765 [screenshot-dir]  */
import { createRequire } from "module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const BASE = process.argv[2] || "http://127.0.0.1:8765";
const SHOTS = process.argv[3] || "";
const PW = "echo2026";
const results = [];
const ok = (name, cond, detail = "") => { results.push({ name, ok: !!cond, detail }); console.log(`${cond ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`); };

const EXPECT = {
  founder: { home: "/dashboard", tabs: 11, admin: false, manage: false },
  mentor: { home: "/dashboard", tabs: 11, admin: false, manage: false },
  manager: { home: "/dashboard", tabs: 13, admin: false, manage: true },
  admin: { home: "/admin/engines", tabs: 19, admin: true, manage: true },
};

async function signIn(page, user) {
  await page.goto(BASE + "/");
  await page.getByLabel(/^Username/).fill(user);
  await page.getByLabel(/^Password/).fill(PW);
  await page.locator("form button.btn-primary").click();
  await page.waitForSelector("nav[aria-label=Main]");
}
const activeTab = (page) => page.locator("main > div[data-tab]:visible");

async function crawlRole(browser, role) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push(String(e)));
  await signIn(page, role);
  await page.waitForLoadState("networkidle");
  const e = EXPECT[role];
  ok(`${role}: lands on ${e.home}`, new URL(page.url()).pathname === e.home, new URL(page.url()).pathname);
  const items = page.locator("nav[aria-label=Main] button");
  const n = await items.count();
  ok(`${role}: sidebar shows ${e.tabs} tabs for the role`, n === e.tabs, `${n}`);
  for (let i = 0; i < n; i++) {
    const it = items.nth(i);
    const label = (await it.innerText()).split("\n")[0];
    await it.click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(150);
    const tab = activeTab(page);
    const visible = await tab.count();
    const text = visible ? await tab.innerText() : "";
    const bad = /Request failed|Not Found|Internal Server Error|could not|Traceback/i.test(text.slice(0, 3000)) && !/could not reach/i.test(text);
    ok(`${role}: "${label}" opens`, visible === 1 && !bad && text.length > 40, `${new URL(page.url()).pathname}${bad ? " shows an error" : ""}`);
    if (SHOTS && ["admin", "founder"].includes(role)) await page.screenshot({ path: `${SHOTS}/${role}-${new URL(page.url()).pathname.replace(/\W+/g, "_")}.png` });
  }
  if (!e.admin) {
    await page.goto(BASE + "/admin/engines");
    await page.waitForSelector("main");
    ok(`${role}: admin page is refused`, (await page.locator("main").innerText()).includes("Your role does not open this page"));
  }
  if (!e.manage) {
    await page.goto(BASE + "/tasks");
    await page.waitForSelector("main");
    ok(`${role}: task queue is refused`, (await page.locator("main").innerText()).includes("Your role does not open this page"));
  }
  ok(`${role}: no console errors`, errors.filter((x) => !/401|403|404|Forbidden|Unauthorized/.test(x)).length === 0, errors.slice(0, 3).join(" | "));
  await ctx.close();
}

async function shellChecks(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await signIn(page, "manager");
  const nav = (label) => page.locator("nav[aria-label=Main] button", { hasText: label }).first().click();

  // tab state is kept: a filter typed in the Library survives a trip to another tab
  await nav("Knowledge Library");
  const filter = page.getByLabel("Filter by title");
  await filter.fill("PayKirana");
  await page.waitForLoadState("networkidle");
  await nav("Decision Timeline");
  await page.waitForLoadState("networkidle");
  const tlTab = page.locator('main > div[data-tab="/timeline"]');
  await page.waitForFunction(() => (document.querySelector('main > div[data-tab="/timeline"]')?.scrollHeight ?? 0) > 2000);
  await tlTab.evaluate((el) => { el.scrollTop = 300; });
  await page.waitForTimeout(200);  // let the scroll event land, as it would for a person
  const before = await tlTab.evaluate((el) => el.scrollTop);
  await nav("Ask Echo");
  await page.getByLabel("Question").fill("Why did PayKirana switch away from Northbank?");
  await page.getByLabel("Send").click();
  await page.waitForSelector("text=sources", { timeout: 60000 });
  await nav("Dashboard");
  await nav("Knowledge Library");
  ok("keep-alive: Library filter kept after switching tabs", (await filter.inputValue()) === "PayKirana");
  await nav("Decision Timeline");
  await page.waitForTimeout(300);
  const after = await tlTab.evaluate((el) => el.scrollTop);
  ok("keep-alive: Timeline scroll position kept", before >= 250 && after === before, `${before} → ${after}`);
  await nav("Ask Echo");
  ok("keep-alive: Ask answer still shown after switching tabs", await activeTab(page).locator("text=Northbank").first().isVisible());

  // chat fork from an answer, then rewind a question
  await page.waitForSelector("text=Fork from here");
  await activeTab(page).locator("button", { hasText: "Fork from here" }).first().click();
  await page.waitForSelector("text=Forked from an earlier conversation");
  ok("chat: fork opens a copy that links to its parent", true);
  await activeTab(page).locator(".group").first().hover();
  await activeTab(page).locator("button", { hasText: "Edit and ask again" }).first().click();
  await page.waitForTimeout(500);
  ok("chat: rewind puts the question back in the box", (await page.getByLabel("Question").inputValue()).includes("Northbank"));

  // FAQ entry, then the same question in Ask shows it
  await nav("FAQ");
  await activeTab(page).locator("button", { hasText: "New entry" }).click();
  await page.locator("[role=dialog] input").first().fill("How do I book the hub demo room?");
  await page.locator("[role=dialog] textarea").first().fill("SAMPLE: on the hub calendar, two days ahead.");
  await page.locator("button", { hasText: /^Save$/ }).click();
  await page.waitForSelector("text=How do I book the hub demo room?");
  ok("FAQ: manager adds an entry", true);

  // sync between browser tabs: a change in one tab refreshes the other without reloading
  const other = await ctx.newPage();
  await other.goto(BASE + "/faq");
  await other.waitForSelector("text=How do I book the hub demo room?");
  await page.evaluate(() => fetch("/api/faqs", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question: "SAMPLE: where is the 3D printer?", answer: "SAMPLE: lab 2.", visibility: "programme" }) }));
  // the fetch above bypasses the app; make one change through the app so it broadcasts
  await activeTab(page).locator("button", { hasText: "How do I book the hub demo room?" }).first().click();
  await activeTab(page).locator("button", { hasText: "Edit" }).first().click();
  await page.locator("button", { hasText: /^Save$/ }).click();
  await other.waitForSelector("text=SAMPLE: where is the 3D printer?", { timeout: 8000 }).then(() => ok("sync: another browser tab refreshed after a change", true))
    .catch(() => ok("sync: another browser tab refreshed after a change", false));
  await other.close();

  // wiki, task queue
  await nav("Wiki");
  await activeTab(page).locator("button", { hasText: "Priya Raman" }).first().click();
  await activeTab(page).locator("text=document(s) you can read").waitFor();
  ok("wiki: a page opens with its documents", (await activeTab(page).innerText()).includes("document(s) you can read"));
  await nav("Task Queue");
  await activeTab(page).locator("text=Recently finished").waitFor();
  ok("task queue: counts shown", (await activeTab(page).innerText()).includes("Ready"));

  // upload with a named language, then the processing timeline in the drawer
  await nav("Knowledge Library");
  await activeTab(page).locator("button", { hasText: "Add document" }).click();
  await page.locator("[role=dialog] button", { hasText: "Paste text" }).click();
  await page.locator("[role=dialog] textarea").first().fill("हमने यह फैसला किया है कि नया बैंक बेहतर है और हम अगले महीने से इसका उपयोग करेंगे। SAMPLE " + Date.now());
  await page.locator("[role=dialog] select", { hasText: "Detect automatically" }).selectOption("hi");
  await page.locator("button", { hasText: "Add and process" }).click();
  await page.waitForSelector("text=Processing timeline", { timeout: 60000 });
  const drawer = await page.locator("[role=dialog]").last().innerText();
  ok("upload: Hindi document processed with a timeline", drawer.includes("translate") && drawer.includes("original: Hindi"), drawer.slice(0, 120).replace(/\n/g, " "));
  await page.keyboard.press("Escape");

  // hideable sidebar, kept after reload; interface language kept in a cookie
  await page.locator("body").click({ position: { x: 900, y: 10 } });
  await page.keyboard.press("[");
  ok("sidebar: [ hides it", (await page.locator("aside[aria-label=Sidebar]").count()) === 0);
  await page.getByLabel(/Language/).first().selectOption("hi");
  ok("language: switching to Hindi changes the interface", (await page.locator("header").innerText()).includes("सूचनाएँ") || (await page.locator("header input").getAttribute("placeholder")).includes("Echo से पूछें"));
  const t0 = Date.now();
  await page.reload();
  await page.waitForSelector("header");
  const shellMs = Date.now() - t0;
  ok("reload: shell shows at once from the saved sign-in (no loading screen)", !(await page.locator("text=Loading Echo").count()), `${shellMs} ms`);
  ok("reload: sidebar stays hidden", (await page.locator("aside[aria-label=Sidebar]").count()) === 0);
  ok("reload: language stays Hindi", (await page.locator("html").getAttribute("lang")) === "hi");
  const cookies = await ctx.cookies();
  ok("cookies: echo_lang and echo_sidebar set, session cookie HttpOnly", cookies.some((c) => c.name === "echo_lang" && c.value === "hi")
    && cookies.some((c) => c.name === "echo_sidebar") && cookies.some((c) => c.name === "echo_session" && c.httpOnly));
  await page.locator("header button").first().click();
  await page.getByLabel(/भाषा|Language/).first().selectOption("en");
  ok("sidebar: header button shows it again", (await page.locator("aside[aria-label=Sidebar]").count()) === 1);

  // sign out clears the cached data
  await page.locator("aside button", { hasText: "Sign out" }).click();
  await page.waitForSelector("text=Sign in");
  ok("sign out: cached data and saved user cleared", await page.evaluate(() => !sessionStorage.getItem("echo.cache.v1") && !localStorage.getItem("echo.user")));
  await ctx.close();

  // a link opened before signing in comes back after sign-in
  const c2 = await browser.newContext();
  const p2 = await c2.newPage();
  await p2.goto(BASE + "/wiki");
  await p2.getByLabel(/^Username/).fill("founder");
  await p2.getByLabel(/^Password/).fill(PW);
  await p2.locator("form button.btn-primary").click();
  await p2.waitForSelector("nav[aria-label=Main]");
  ok("sign in: returns to the page that was asked for", new URL(p2.url()).pathname === "/wiki", new URL(p2.url()).pathname);
  await c2.close();
}

async function adminChecks(browser) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  await signIn(page, "admin");
  await page.locator("nav[aria-label=Main] button", { hasText: "Experiments" }).click();
  await page.waitForSelector("svg[aria-label='Metric over runs']");
  ok("experiments: metric chart drawn", true);
  const boxes = page.locator("input[type=checkbox][aria-label^=Compare]");
  await boxes.nth(0).check(); await boxes.nth(1).check();
  await page.locator("button", { hasText: /Compare 2 runs/ }).click();
  await page.waitForSelector("text=Only params that differ");
  ok("experiments: two runs compared", (await page.locator("[role=dialog]").innerText()).includes("chunks"));
  await page.keyboard.press("Escape");
  await activeTab(page).locator("button", { hasText: "Test connection" }).click();
  // local-only answers "Runs recorded in Echo's database"; with MLFLOW_TRACKING_URI set, the server answers
  await activeTab(page).locator("text=/Runs recorded in Echo's database|MLflow at .* answered/").last().waitFor();
  ok("experiments: mirror connection test answers", true);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/admin-experiments.png` });
  await page.goto(BASE + "/admin/runs");
  await page.waitForSelector("svg[aria-label='Metric over runs']");
  ok("old Flow Track link opens Experiments", true);
  await ctx.close();
}

const browser = await chromium.launch();
try {
  for (const r of ["founder", "mentor", "manager", "admin"]) await crawlRole(browser, r);
  await shellChecks(browser);
  await adminChecks(browser);
} catch (e) {
  ok("crawl finished without an exception", false, String(e).slice(0, 400));
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
