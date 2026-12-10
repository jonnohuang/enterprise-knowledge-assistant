// Drive the same-origin UI in Chrome using its local DevTools protocol.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const manifest = JSON.parse(await readFile("evaluation/hosted-r1/campaign.json", "utf8"));
const caseData = manifest.browser_demo;
const directory = await mkdtemp(join(tmpdir(), "eka-hosted-browser-"));
const token = randomBytes(32).toString("hex");
const app = spawn("python", ["-m", "scripts.hosted_browser"], {
  env: { ...process.env, EKA_BROWSER_WORKDIR: directory, EKA_BROWSER_TOKEN: token },
  stdio: "inherit",
});
let chrome;
let client;
let snapshot;

async function until(read) {
  const expires = Date.now() + 20_000;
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

try {
  const appPort = await until(() => readFile(join(directory, "app-port"), "utf8"));
  const site = "http://127.0.0.1:" + appPort;
  await until(async () => (await fetch(site + "/readyz")).ok);
  const profile = join(directory, "chrome");
  chrome = spawn(process.env.EKA_CHROME || "google-chrome", [
    "--headless", "--no-sandbox", "--no-first-run", "--disable-background-networking",
    "--disable-component-update", "--disable-sync", "--disable-dev-shm-usage",
    "--remote-debugging-port=0", "--user-data-dir=" + profile, site,
  ], { stdio: "ignore" });
  const chromeFailure = new Promise((_, reject) => chrome.once("error", reject));
  const devtoolsFile = await Promise.race([
    until(() => readFile(join(profile, "DevToolsActivePort"), "utf8")),
    chromeFailure,
  ]);
  const [browserPort] = devtoolsFile.split("\n");
  const tab = await until(async () => {
    const response = await fetch("http://127.0.0.1:" + browserPort + "/json/list");
    return (await response.json()).find(item => item.url === site + "/");
  });
  client = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    client.addEventListener("open", resolve, { once: true });
    client.addEventListener("error", reject, { once: true });
  });
  let id = 0;
  async function evaluate(expression) {
    const current = ++id;
    const reply = await new Promise((resolve, reject) => {
      function onMessage(message) {
        const data = JSON.parse(message.data);
        if (data.id !== current) return;
        clearTimeout(timer);
        client.removeEventListener("message", onMessage);
        if (data.error || data.result.exceptionDetails) reject(new Error("Chrome evaluation failed"));
        else resolve(data.result.result.value);
      }
      const timer = setTimeout(() => {
        client.removeEventListener("message", onMessage);
        reject(new Error("Chrome evaluation timed out"));
      }, 5_000);
      client.addEventListener("message", onMessage);
      client.send(JSON.stringify({ id: current, method: "Runtime.evaluate",
        params: { expression, returnByValue: true } }));
    });
    return reply;
  }
  await until(() => evaluate("document.readyState === 'complete' && !!document.querySelector('#query')"));
  const submit = (question, firmware = "") => evaluate(`
    document.querySelector("#credential").value = ${JSON.stringify(token)};
    document.querySelector("#question").value = ${JSON.stringify(question)};
    document.querySelector("#firmware").value = ${JSON.stringify(firmware)};
    document.querySelector("#query button").click();
    true;
  `);
  await submit("Unapproved browser question");
  await until(() => evaluate('document.querySelector("#status").textContent === "Access is denied."'));
  await submit(caseData.question, caseData.firmware);
  await until(() => evaluate('document.querySelector("#result h2")?.textContent === "Answer"'));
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
    evidenceFocus: document.activeElement.id
  })`);
  if (process.env.EKA_BROWSER_REPORT) {
    await writeFile(process.env.EKA_BROWSER_REPORT, snapshot + "\n", { flag: "wx" });
  }
  console.log("Mocked hosted Chrome flow passed (denial, answer, current evidence and focus)");
} finally {
  client?.close();
  if (chrome) {
    chrome.kill();
    if (chrome.exitCode === null && chrome.signalCode === null) {
      await Promise.race([new Promise(resolve => chrome.once("exit", resolve)), delay(2_000)]);
    }
  }
  app.kill();
  if (app.exitCode === null && app.signalCode === null) {
    await Promise.race([new Promise(resolve => app.once("exit", resolve)), delay(2_000)]);
  }
  await rm(directory, { recursive: true, force: true, maxRetries: 3 });
}
