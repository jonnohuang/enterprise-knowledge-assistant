// Drive the same-origin UI in Chrome using its local DevTools protocol.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { delimiter, join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { pathToFileURL } from "node:url";
import { checkPortfolio, checkScale } from "./portfolio-browser.mjs";
import { checkR3 } from "./r3-browser.mjs";

const manifest = JSON.parse(await readFile("evaluation/hosted-r1/campaign.json", "utf8"));
const mode = process.env.EKA_BROWSER_MODE;
const r3 = mode === "portfolio-r3-mock";
const productUx = mode === "framework-product-ux";
const ownerUx = mode === "framework-owner-ux" || productUx;
const scale = mode === "portfolio-scale";
const corrective = mode === "corrective";
const localRag = mode === "local-rag";
const customer = mode === "framework-customer";
const recovery = mode === "framework-recovery" || customer;
const geminiP2C = mode === "gemini-p2c";
const p2c = mode === "anthropic" || geminiP2C;
const live = !ownerUx && !r3 && !scale && !corrective && !localRag && !p2c && !recovery && process.env.EKA_PROVIDER === "gemini-development";
const standalone = mode === "portfolio-standalone";
const preview = ["preview", "portfolio-preview"].includes(mode) || standalone;
const portfolio = ["portfolio", "portfolio-preview"].includes(mode) || standalone;
const offline = preview || ["offline", "portfolio"].includes(mode);
const developmentCases = live
  ? (await readFile("evaluation/hosted-r1/development.jsonl", "utf8")).trim().split("\n").map(line => JSON.parse(line))
  : [];
const caseData = offline ? { question: "What does E42 mean?", firmware: "2.3" }
  : live ? developmentCases.find(row => row.id === "reed-handoff") : manifest.browser_demo;
const directory = await mkdtemp(join(tmpdir(), "eka-hosted-browser-"));
const token = randomBytes(32).toString("hex");
const port = live || localRag || p2c || recovery ? Number(process.env.EKA_BROWSER_PORT || 8765) : null;
if (recovery && !process.env.EKA_FRAMEWORK_RECORDING_STATE) {
  throw new Error("Framework browser check requires the shared recording-suite state directory");
}
if (customer && !process.env.EKA_FRAMEWORK_PROFILES) {
  throw new Error("Customer framework check requires the existing verified release");
}
const app = standalone || p2c ? null : spawn(process.env.EKA_PYTHON || "python", localRag
  ? ["-m", "src.eka.demo", "serve", "--port", String(port),
    "--knowledge-profiles", process.env.EKA_BROWSER_KNOWLEDGE,
    "--local-rag", process.env.EKA_BROWSER_LOCAL_RAG]
  : recovery
  ? ["-m", "src.eka.demo", "serve", "--port", String(port),
    "--framework-recording-state", process.env.EKA_FRAMEWORK_RECORDING_STATE,
    "--framework-surface", "browser",
    ...(customer ? ["--framework-profiles", process.env.EKA_FRAMEWORK_PROFILES] : [])]
  : live
  ? ["-m", "src.eka.demo", "serve", "--port", String(port)]
  : ownerUx ? ["-m", "tests.browser_owner_oa"] : r3 ? ["tests/browser_r3.py"] : ["-m", "scripts.hosted_browser"], {
  env: { ...process.env, EKA_BROWSER_WORKDIR: directory, EKA_BROWSER_TOKEN: token,
    ...(live ? { EKA_MODE: "demo", EKA_DEMO_PRINCIPAL: caseData.principal,
      EKA_DEMO_TOKEN: token, EKA_BROWSER_SESSIONS: "1" } : {}),
    ...(recovery ? { EKA_DEMO_TOKEN: token } : {}),
    ...(r3 ? { GEMINI_API_KEY: "", EKA_PROVIDER: "", PYTHONPATH: [resolve("src"), process.env.PYTHONPATH].filter(Boolean).join(delimiter) } : {}) },
  stdio: "inherit",
});
let chrome;
let client;
let snapshot;

async function until(read, timeout = 20_000) {
  const expires = Date.now() + timeout;
  while (Date.now() < expires) {
    try {
      const value = await read();
      if (value) return value;
    } catch (error) {
      if (!["ENOENT", "ECONNREFUSED"].includes(error.code ?? error.cause?.code)) throw error;
    }
    await delay(100);
  }
  throw new Error("Browser check timed out");
}

async function windowsDevToolsPort() {
  if (process.platform !== "win32") return 0;
  const listener = createServer();
  await new Promise((resolvePort, reject) => {
    listener.once("error", reject);
    listener.listen(0, "127.0.0.1", resolvePort);
  });
  const chosen = listener.address().port;
  await new Promise((resolveClose, reject) =>
    listener.close(error => error ? reject(error) : resolveClose()));
  return chosen;
}

try {
  let site;
  let page;
  if (standalone) {
    page = pathToFileURL(resolve(process.env.EKA_STANDALONE || "preview/interactive-recorded-demo.html")).href;
  } else {
    const appPort = port ?? await until(() => readFile(join(directory, "app-port"), "utf8"));
    site = "http://127.0.0.1:" + appPort;
    page = site + (preview ? "/project/" : "/");
    await until(async () => (await fetch(preview ? page : site + "/readyz")).ok);
  }
  const profile = join(directory, "chrome");
  const windowsPort = await windowsDevToolsPort();
  chrome = spawn(process.env.EKA_CHROME || "google-chrome", [
    "--headless", "--no-sandbox", "--no-first-run", "--disable-background-networking",
    "--disable-component-update", "--disable-sync", "--disable-dev-shm-usage",
    "--no-proxy-server", "--window-size=1280,1100",
    "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=" + windowsPort,
    "--user-data-dir=" + profile, "about:blank",
  ], { stdio: "ignore", env: { ...process.env, GEMINI_API_KEY: "" } });
  const chromeFailure = new Promise((_, reject) => chrome.once("error", reject));
  const devtoolsFile = windowsPort ? String(windowsPort) : await Promise.race([
    until(async () => {
      try {
        return await readFile(join(profile, "DevToolsActivePort"), "utf8");
      } catch (error) {
        // Chrome can briefly hold an exclusive lock while writing this file.
        if (process.platform === "win32" && error.code === "EBUSY") return null;
        throw error;
      }
    }),
    chromeFailure,
  ]);
  const [browserPort] = devtoolsFile.split("\n");
  const tab = await Promise.race([
    until(async () => {
      const response = await fetch("http://127.0.0.1:" + browserPort + "/json/list");
      return (await response.json()).find(item => item.type === "page");
    }, windowsPort ? 45_000 : 20_000),
    chromeFailure,
  ]);
  client = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    client.addEventListener("open", resolve, { once: true });
    client.addEventListener("error", reject, { once: true });
  });
  let id = 0;
  async function call(method, params) {
    const current = ++id;
    const reply = await new Promise((resolve, reject) => {
      function onMessage(message) {
        const data = JSON.parse(message.data);
        if (data.id !== current) return;
        clearTimeout(timer);
        client.removeEventListener("message", onMessage);
        if (data.error || data.result.exceptionDetails) reject(new Error("Chrome evaluation failed"));
        else resolve(data.result);
      }
      const timer = setTimeout(() => {
        client.removeEventListener("message", onMessage);
        reject(new Error("Chrome did not reply to " + method));
      }, 5_000);
      client.addEventListener("message", onMessage);
      client.send(JSON.stringify({ id: current, method, params }));
    });
    return reply;
  }
  async function evaluate(expression) {
    return (await call("Runtime.evaluate", { expression, returnByValue: true })).result.value;
  }
  await call("Page.navigate", { url: page });
  await until(() => evaluate("document.readyState === 'complete' && !!document.querySelector('#query')"));
  if (productUx) await checkProductUx();
  else if (ownerUx) await checkOwnerUx();
  else if (r3) await checkR3({ call, evaluate, until, token });
  else if (scale) await checkScale({ call, evaluate, until });
  else if (corrective) await checkCorrective();
  else if (localRag) await checkLocalRag();
  else if (customer) await checkCustomer();
  else if (recovery) await checkRecovery();
  else if (p2c) await checkP2C();
  else if (portfolio) await checkPortfolio({ call, evaluate, until, replay: preview });
  else await checkLegacy();
  if (standalone) {
    await evaluate('document.querySelector("#data-notices").click()');
    assert.equal(await evaluate('document.querySelector("#source-terms").open'), true);
    assert.equal(await evaluate('performance.getEntriesByType("resource").length'), 0);
  }

  async function checkProductUx() {
    const state = (expression) => evaluate(
      `(() => { const el = id => document.getElementById(id); return (${expression}); })()`,
    );
    const action = (body) => evaluate(
      `(() => { const el = id => document.getElementById(id); ${body}; return true; })()`,
    );
    await until(() => state('!el("sign-in").disabled'));
    await action(`el("credential").value = ${JSON.stringify(token)}; el("sign-in").click()`);
    await until(() => state('!el("external-consent").disabled'));
    await action('el("external-consent").click()');
    await until(() => state('!el("ask").disabled'));
    for (let i = 0; i < 2; i++) {
      await action(`
        el("question").value = "If I start remotely, what happens in the first week of onboarding?";
        el("query").requestSubmit()
      `);
      await until(() => state('el("result").dataset.state === "answered" && !el("ask").disabled'));
    }
    assert.equal(await state('!el("conversation-history").hidden && !el("answer-follow-up")'), true);
    assert.match(await state('el("conversation-history").textContent'), /If I start remotely/);
    await action('el("conversation-history").querySelector("a").click()');
    await until(() => state('!el("source").hidden'));
    await action(`el("question").value = "Unsent draft";
      el("question").dispatchEvent(new Event("input")); el("clear-question").click();`);
    assert.equal(await state('!el("conversation-history").hidden && el("question").value === ""'), true);
    await action('el("question").value = "Unsent draft"; el("new-conversation").click()');
    await until(() => state('el("status").textContent === "Started a new conversation."'));
    assert.equal(await state('el("conversation-history").hidden && el("question").value === "" && el("source").hidden'), true);
    assert.equal(await state('!el("query").contains(el("sign-out"))'), true);
    console.log("Product Chromium passed visible transcript, prior citation, clear draft and conversation reset");
  }

  async function checkOwnerUx() {
    const state = (expression) => evaluate(
      `(() => { const el = id => document.getElementById(id); return (${expression}); })()`,
    );
    const action = (body) => evaluate(
      `(() => { const el = id => document.getElementById(id); ${body}; return true; })()`,
    );
    await until(() => state('!el("sign-in").disabled'));
    await action(`el("credential").value = ${JSON.stringify(token)}; el("sign-in").click()`);
    await until(() => state('!el("external-consent").disabled'));
    await action('el("external-consent").click()');
    await until(() => state('!el("ask").disabled'));
    await action(`
      const fetchNow = window.fetch;
      window.fetch = async (path, options) => {
        if (path === "/demo/conversation/reset" && window.failReset) {
          window.failReset = false;
          return Response.json({ error: { message: "Recorded reset failure" } }, { status: 503 });
        }
        if (path === "/demo/query") window.sentFollowUp = new Headers(options.headers).has("X-EKA-Follow-Up");
        const response = await fetchNow(path, options);
        if (path === "/demo/usage") await new Promise(resolve => { window.resumeUsage = resolve; });
        return response;
      };
      el("question").value = "If I start remotely, what happens in the first week of onboarding?";
      el("query").requestSubmit()
    `);
    await until(() => state('window.resumeUsage && el("result").dataset.state === "answered"'));
    assert.equal(await state('el("status").textContent'), "");
    assert.equal(await state('el("ask").disabled && !el("new-conversation").disabled'), true);
    assert.match(await state('el("query-capacity").textContent'), /Checking remaining question capacity/);
    await action('window.resumeUsage(); delete window.resumeUsage');
    await until(() => state('!el("ask").disabled'));
    await action('el("result").querySelector("a").click()');
    await until(() => state('!el("source").hidden'));
    await action(`
      el("answer-follow-up").click();
      el("question").value = "Discard this draft";
      el("question").dispatchEvent(new Event("input"));
      el("clear-question").click()
    `);
    assert.equal(await state('el("question").value === "" && !el("follow-up-mode").hidden'), true);
    assert.equal(await state('el("result").dataset.state === "answered" && !el("source").hidden'), true);
    await action('el("question").value = "Keep this draft"; el("cancel-follow-up").click()');
    assert.equal(await state('el("follow-up-mode").hidden && el("question").value === "Keep this draft"'), true);
    await action('el("answer-follow-up").click(); window.failReset = true; el("new-conversation").click()');
    assert.equal(await state('el("follow-up-mode").hidden && !el("answer-follow-up")'), true);
    await until(() => state('el("status").textContent.includes("Your next question will be standalone")'));
    assert.equal(await state('el("result").dataset.state === "answered" && !el("source").hidden'), true);
    assert.equal(await state('el("question").value'), "Keep this draft");

    await action(`
      el("question").value = "My Social Security number is 000-12-3456. How do I report an incident?";
      el("query").requestSubmit()
    `);
    await until(() => state('window.resumeUsage && el("result").dataset.state === "error"'));
    assert.equal(await state('window.sentFollowUp'), false);
    assert.equal(await state('el("status").textContent'), "");
    await action('window.resumeUsage(); delete window.resumeUsage');
    await until(() => state('el("query-capacity").textContent.startsWith("Question limit reached")'));
    assert.match(await state('el("query-capacity").textContent'), /Question limit reached/);
    assert.equal(await state('el("ask").disabled && !el("new-conversation").disabled'), true);
    assert.match(await state('el("result").textContent'), /without personal/);
    assert.match(await state('el("live-usage").textContent'), /0 questions remaining · 69 recorded starts/);
    await action('el("question").value = "Keep this draft"; el("new-conversation").click()');
    await until(() => state('el("status").textContent.startsWith("Started a new conversation")'));
    assert.equal(await state('el("result").dataset.state === "idle" && el("source").hidden'), true);
    assert.equal(await state('el("question").value'), "Keep this draft");
    await action(`
      window.recordedUsage = {
        resource_based: true, admissions: 8, bound_queries: 7, provider_starts: 21,
        accounted_nano_usd: 12000300, expires_at: "2026-12-30T01:00:00Z",
        consent: true, capacity_reason: null,
      };
      showUsage(window.recordedUsage);
    `);
    assert.match(await state('el("live-usage").textContent'), /8 admissions · 7 bound questions · 21 provider starts/);
    assert.equal(await state('el("query-capacity").hidden && !el("ask").disabled'), true);
    await action('showUsage({ ...window.recordedUsage, capacity_reason: "unknown_usage" });');
    assert.match(await state('el("query-capacity").textContent'), /usage could not be reconciled/);
    assert.equal(await state('el("ask").disabled && !el("new-conversation").disabled'), true);
    await action('showUsage({ ...window.recordedUsage, capacity_reason: "spend_limit" });');
    assert.match(await state('el("query-capacity").textContent'), /budget cannot cover another question/);
    await action('showUsage({ ...window.recordedUsage, capacity_reason: "quota" });');
    assert.match(await state('el("query-capacity").textContent'), /provider quota cannot cover/);
    console.log("Owner Chromium passed conditional onboarding, reset and fixed-count and resource-based usage");
  }

  async function checkP2C() {
    await until(() => evaluate('document.querySelector("#mode").textContent === "Private knowledge assistant"'));
    assert.equal(await evaluate('document.querySelector("#role-picker").hidden'), true);
    const provider = geminiP2C ? /Google Gemini/ : /Anthropic/;
    assert.match(await evaluate('document.querySelector("#consent-text").textContent'), provider);
    if (geminiP2C) assert.match(await evaluate('document.querySelector("#model-description").textContent'),
      /gemini-embedding-001/);
    assert.equal(await evaluate('document.querySelector("#external-consent").checked'), false);
    const accessToken = (await readFile(process.env.EKA_BROWSER_TOKEN_FILE, "utf8")).trim();
    await until(() => evaluate('!document.querySelector("#sign-in").disabled'));
    await evaluate(`document.querySelector("#credential").value = ${JSON.stringify(accessToken)};
      document.querySelector("#sign-in").click(); true;`);
    await until(() => evaluate('!document.querySelector("#ask").disabled'));
    await evaluate(`document.querySelector("#question").value = "Which web browser should I use?";
      document.querySelector("#external-consent").click();
      document.querySelector("#query").requestSubmit(); true;`);
    await until(() => evaluate('!document.querySelector("#ask").disabled'), 65_000);
    assert.match(await evaluate('document.querySelector("#result").textContent'), /Google Chrome/i);
    const model = geminiP2C ? /gemini-3.1-flash-lite/ : /claude-haiku-5-5/;
    assert.match(await evaluate('document.querySelector("#result details").textContent'), model);
    assert.equal(await evaluate('document.querySelector("#external-consent").checked'), false);
    assert.equal(await evaluate('document.querySelector("#result a").getAttribute("href")'), "#source");
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.activeElement.id === "source"'));
    assert.match(await evaluate('document.querySelector("#source a").href'), /gitlab\.com/);
    await evaluate('document.querySelector("#source button").click()');
    assert.equal(await evaluate('document.activeElement.classList.contains("claim-source")'), true);
    await call("Network.clearBrowserCookies");
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.querySelector("#status").textContent.includes("session expired")'));
    assert.equal(await evaluate('document.querySelector("#source").hidden'), true);
    console.log("P2-C Chromium flow passed with consent, citation reopening and expired-session denial");
  }

  async function checkRecovery() {
    await until(() => evaluate('document.querySelector("#mode").textContent === "Framework recording"'));
    assert.match(await evaluate('document.querySelector("#model-description").textContent'), /LlamaIndex SimpleSummarize/);
    assert.equal(await evaluate('document.querySelector("#ask").disabled'), true);
    await until(() => evaluate('!document.querySelector("#sign-in").disabled'));
    await evaluate(`document.querySelector("#credential").value = ${JSON.stringify(token)};
      document.querySelector("#sign-in").click(); true;`);
    await until(() => evaluate('!document.querySelector("#external-consent").disabled'));
    assert.equal(await evaluate('document.querySelector("#ask").disabled'), true);
    await evaluate('document.querySelector("#guided-questions button").click(); document.querySelector("#external-consent").click()');
    await until(() => evaluate('!document.querySelector("#ask").disabled'));
    const usageCount = () => evaluate('Number(document.querySelector("#live-usage").textContent.match(/(\\d+) provider attempts remaining/)[1])');
    const start = await usageCount();
    for (let n = 1; n <= 2; n++) {
      await evaluate('document.querySelector("#query").requestSubmit()');
      await until(() => evaluate('document.querySelector("#result").dataset.state === "answered" && !document.querySelector("#ask").disabled'));
      assert.equal(await usageCount(), start - 2 * n);
      assert.equal(await evaluate('document.querySelector("#external-consent").checked'), true);
      assert.match(await evaluate('document.querySelector("#result").textContent'), /reception scanner/);
      assert.match(await evaluate('document.querySelector("#result").textContent'), /reception return slot/);
    }
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.activeElement.id === "source"'));
    assert.match(await evaluate('document.querySelector("#source blockquote").textContent'), /badge/);
    await evaluate('document.querySelector("#external-consent").click()');
    await until(() => evaluate('!document.querySelector("#external-consent").checked && !document.querySelector("#external-consent").disabled'));
    assert.equal(await evaluate('document.querySelector("#ask").disabled'), true);
    console.log("Framework recovery Chromium flow passed: one grant, two answers, citation, recorded usage and revocation");
  }

  async function checkCustomer() {
    await until(() => evaluate('document.querySelectorAll("#scenarios button").length === 2'));
    assert.match(await evaluate('document.querySelector("#model-description").textContent'), /LlamaIndex SimpleSummarize/);
    await until(() => evaluate('!document.querySelector("#sign-in").disabled'));
    await evaluate(`document.querySelector("#credential").value = ${JSON.stringify(token)};
      document.querySelector("#sign-in").click(); true;`);
    await until(() => evaluate('!document.querySelector("#external-consent").disabled && document.querySelector("#manual-access").hidden'));
    const grant = async () => {
      assert.equal(await evaluate('document.querySelector("#ask").disabled'), true);
      await evaluate('document.querySelector("#external-consent").click(); true;');
      await until(() => evaluate('!document.querySelector("#ask").disabled'));
    };
    const submit = async () => {
      await evaluate('document.querySelector("#guided-questions button").click(); document.querySelector("#query").requestSubmit(); true;');
      await until(() => evaluate('document.querySelector("#result").dataset.state === "answered" && !document.querySelector("#ask").disabled'));
      assert.match(await evaluate('document.querySelector("#result h2").textContent'), /Partial answer/);
      await evaluate('document.querySelector("#result a").click()');
      await until(() => evaluate('document.activeElement.id === "source"'));
      assert.ok(await evaluate('document.querySelector("#source blockquote").textContent.length'));
    };
    await grant();
    await submit();
    assert.match(await evaluate('document.querySelector("#source a").href'), /gitlab\.com/);
    await evaluate('document.querySelector("#scenarios button:last-child").click(); true;');
    await until(() => evaluate('!document.querySelector("#external-consent").disabled && !document.querySelector("#external-consent").checked'));
    await grant();
    await submit();
    await submit();
    assert.match(await evaluate('document.querySelector("#source a").href'), /wix\.com/);
    await evaluate('document.querySelector("#external-consent").click(); true;');
    await until(() => evaluate('!document.querySelector("#external-consent").disabled && !document.querySelector("#external-consent").checked'));
    assert.equal(await evaluate('document.querySelector("#ask").disabled'), true);
    console.log("Customer framework Chromium passed profile switch, distinct grants, repeated consent, citations and revocation");
  }

  async function checkLocalRag() {
    await until(() => evaluate('!document.querySelector("#ask").disabled'));
    assert.match(await evaluate('document.querySelector("#mode").textContent'), /Local AI/);
    assert.match(await evaluate('document.querySelector("#model-description").textContent'), /Qwen.*Local CPU/);
    assert.equal(await evaluate('document.querySelector("#external-processing").hidden'), true);
    const submit = async input => {
      await evaluate(`document.querySelector("#question").value = ${JSON.stringify(input)};
        document.querySelector("#query").requestSubmit(); true;`);
      await until(() => evaluate('!document.querySelector("#ask").disabled'), 183_000);
    };
    await submit("Which desktop browser is the corporate default for company work?");
    assert.equal(await evaluate('document.querySelector("#result").dataset.state'), "answered");
    assert.match(await evaluate('document.querySelector("#result").textContent'), /Google Chrome/i);
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.activeElement.id === "source"'));
    assert.match(await evaluate('document.querySelector("#source a").href'), /gitlab\.com/);
    await call("Network.clearBrowserCookies");
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.querySelector("#status").textContent.includes("reopen citations")'));
    assert.equal(await evaluate('document.querySelector("#source").hidden'), true);
    await evaluate('window.ekaBeforeReload = true');
    await call("Page.reload");
    await until(() => evaluate('!window.ekaBeforeReload && document.querySelector("#ask")?.disabled === false && !!document.querySelector("#scenarios button:last-child")'));
    await evaluate('document.querySelector("#scenarios button:last-child").click()');
    await submit("Has the shop already applied the free-shipping offer to my current order?");
    assert.equal(await evaluate('document.querySelector("#result").dataset.state'), "abstained");
    assert.match(await evaluate('document.querySelector("#result").textContent'), /individual.*account/);
    console.log("Local RAG rendered a verified citation and treated individual order status as unavailable");
  }

  async function checkCorrective() {
    await until(() => evaluate('!document.querySelector("#ask").disabled'));
    assert.deepEqual(await evaluate(`Array.from(document.querySelectorAll("#scenarios button"),
      button => [button.textContent, button.getAttribute("aria-pressed")])`), [
      ["Employee Knowledge Assistant", "true"], ["Wix Customer Support", "false"],
    ]);
    assert.match(await evaluate('document.querySelector("#mode-description").textContent'), /No external inference/);
    async function submit(input, state) {
      await evaluate(`document.querySelector("#question").value = ${JSON.stringify(input)};
        document.querySelector("#query").requestSubmit(); true;`);
      await until(() => evaluate(`!document.querySelector("#ask").disabled &&
        document.querySelector("#result").dataset.state === ${JSON.stringify(state)}`));
    }
    await submit("Where do I log planned vacation?", "answered");
    assert.match(await evaluate('document.querySelector("#result p").textContent'), /Workday/);
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('document.activeElement.id === "source"'));
    assert.match(await evaluate('document.querySelector("#source a").href'), /gitlab\.com/);
    await evaluate('document.querySelector("#result details summary").click()');
    assert.match(await evaluate('document.querySelector("#result details[open]").textContent'), /exact spans verified/);
    await evaluate('document.querySelector("#scenarios button:last-child").click()');
    assert.equal(await evaluate('document.querySelector("#source").hidden'), true);
    await submit("Can I get shipping for free?", "answered");
    assert.match(await evaluate('document.querySelector("#result p").textContent'), /seller.+checkout/s);
    await submit("Free shipping", "clarified");
    await submit("What colors are available for the new Neptune submarine?", "abstained");
    await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    assert.equal(await evaluate('document.documentElement.scrollWidth === window.innerWidth'), true);
    console.log("Corrective employee and Wix browser flows passed with citation, diagnostics, clarification and mobile layout");
  }

  async function checkLegacy() {
    await until(() => evaluate('!document.querySelector("#sample-picker").hidden'));
    assert.equal(await evaluate('document.querySelector("#manual-access").hidden'), true);
    const filled = await evaluate(`(() => {
      const sample = document.querySelector("#sample");
      sample.selectedIndex = 1;
      sample.dispatchEvent(new Event("change"));
      return document.querySelector("#question").value === ${JSON.stringify(caseData.question)}
        && document.querySelector("#firmware").value === ${JSON.stringify(caseData.firmware)};
    })()`);
    assert.equal(filled, true);
    const submit = (question, firmware = "") => evaluate(`
      document.querySelector("#question").value = ${JSON.stringify(question)};
      document.querySelector("#firmware").value = ${JSON.stringify(firmware)};
      document.querySelector("#ask").click();
      true;
    `);
    if (!offline) {
      await submit("Unapproved browser question");
      await until(() => evaluate(`
        document.querySelector("#result").dataset.state === "error"
          && document.querySelector("#result [role='alert']")?.textContent === "Access is denied."
      `));
    }
    await submit(caseData.question, caseData.firmware);
    const outcome = () => until(() => evaluate(`
      document.querySelector("#ask").disabled ? null :
      document.querySelector("#result h2")?.textContent || document.querySelector("#status").textContent
    `), 65_000);
    assert.equal(await outcome(), "Answer");
    assert.equal(await evaluate('!!document.querySelector("#result a")'), true);
    await evaluate('document.querySelector("#result a").click()');
    await until(() => evaluate('!document.querySelector("#source").hidden'));
    assert.equal(await evaluate('document.activeElement.id'), "source");
    assert.equal(await evaluate(`document.querySelector("#source blockquote")?.textContent
      === document.querySelector("#result p")?.textContent`), true);
    snapshot = await evaluate(`JSON.stringify({
      heading: document.querySelector("#result h2").textContent,
      claim: document.querySelector("#result p").textContent,
      citation: document.querySelector("#result a").textContent,
      source: document.querySelector("#source blockquote").textContent,
      evidenceFocus: document.activeElement.id,
      claims: Array.from(document.querySelectorAll("#result p"), item => item.textContent)
    })`);
    const evidence = JSON.parse(snapshot);
    if (offline) {
      const escalation = "Where should I send repeated E42 after a confirmed activation?";
      assert.equal(await evaluate('document.querySelector("#demo-role").value'), "aster-operator");
      await submit(escalation, caseData.firmware);
      assert.equal(await outcome(), "No answer");
      await evaluate(`(() => {
        const role = document.querySelector("#demo-role");
        role.value = "aster-escalation";
        role.dispatchEvent(new Event("change"));
      })()`);
      await until(() => evaluate('!document.querySelector("#ask").disabled'));
      await submit(escalation, caseData.firmware);
      assert.equal(await outcome(), "Answer");
      assert.match(await evaluate('document.querySelector("#result p").textContent'), /Harbor Template Review/);
      if (preview) assert.equal(await evaluate('document.body.textContent.includes("Static replay")'), true);
    }
    if (live) {
      assert.equal(evidence.claims.length, 2);
      if (process.env.EKA_BROWSER_SCREENSHOT) {
        const screenshot = await call("Page.captureScreenshot", { format: "png" });
        await writeFile(process.env.EKA_BROWSER_SCREENSHOT, Buffer.from(screenshot.data, "base64"), { flag: "wx" });
      }
      const missing = developmentCases.find(row => row.id === "reed-missing-fact");
      await submit(missing.question, missing.firmware);
      assert.equal(await outcome(), "No answer");
      evidence.abstention = await evaluate('document.querySelector("#result p").textContent');
      assert.equal(evidence.abstention, "No matching evidence was found.");
      const foreign = process.env.EKA_BROWSER_FOREIGN;
      if (foreign) {
        assert.match(foreign, /^[0-9a-f]{64}$/);
        const denied = await fetch(site + "/v1/evidence/" + foreign, {
          headers: { Authorization: "Bearer " + token },
        });
        assert.equal(denied.status, 404);
        evidence.foreignEvidence = denied.status;
      }
    }
    if (!offline) evidence.unapprovedQuestion = 403;
    if (process.env.EKA_BROWSER_REPORT) {
      await writeFile(process.env.EKA_BROWSER_REPORT, JSON.stringify(evidence, null, 2) + "\n", { flag: "wx" });
    }
    console.log(preview ? "Static replay browser flow passed"
      : offline ? "Offline session browser flow passed"
      : live ? "Live Gemini browser flow passed" : "Mocked hosted Chrome flow passed");
  }
} finally {
  client?.close();
  if (chrome) {
    chrome.kill();
    if (chrome.exitCode === null && chrome.signalCode === null) {
      await Promise.race([new Promise(resolve => chrome.once("exit", resolve)), delay(2_000)]);
    }
  }
  if (app) {
    app.kill();
    if (app.exitCode === null && app.signalCode === null) {
      await Promise.race([new Promise(resolve => app.once("exit", resolve)), delay(2_000)]);
    }
  }
  await rm(directory, { recursive: true, force: true, maxRetries: 3 });
}
