// Verify the customer-facing browser flow in either live offline or recorded mode.
import assert from "node:assert/strict";
import { writeFile } from "node:fs/promises";
import { join } from "node:path";

export async function checkPortfolio({ call, evaluate, until, replay }) {
  await until(() => evaluate('!document.querySelector("#guide").hidden'));
  assert.equal(await evaluate('document.querySelector("#mode").textContent'),
    replay ? "Interactive recorded demo" : "Offline demo");
  assert.match(await evaluate('document.querySelector("#model-description").textContent'),
    /Deterministic passage selection.*eka-hashed-tokens \(64 dimensions\)/);
  assert.equal(await evaluate('document.querySelector("#firmware-field").hidden'), true);
  assert.equal(await evaluate('document.querySelector("#manual-access").hidden'), true);

  const guide = index => `document.querySelectorAll("#guided-questions button")[${index}]`;
  const choose = async index => {
    await evaluate(`${guide(index)}.click()`);
    if (!replay) await evaluate('document.querySelector("#ask").click()');
  };
  const outcome = () => until(() => evaluate(`(() => {
    if (document.querySelector("#ask").disabled) return null;
    if (document.querySelector("#result").dataset.state !== "idle") {
      return document.querySelector("#result h2").textContent;
    }
    return document.querySelector("#status").textContent;
  })()`));
  const showCitation = async index => {
    await evaluate(`document.querySelectorAll("#result a")[${index}].click()`);
    await until(() => evaluate('!document.querySelector("#source").hidden'));
    assert.equal(await evaluate("document.activeElement.id"), "source");
    assert.equal(await evaluate(
      `document.querySelector("#source blockquote").textContent === document.querySelectorAll("#result p")[${index}].textContent`
    ), true);
  };
  const changeRole = async role => {
    await evaluate(`(() => {
      const role = document.querySelector("#demo-role");
      role.value = ${JSON.stringify(role)};
      role.dispatchEvent(new Event("change"));
    })()`);
    await until(() => evaluate('!document.querySelector("#ask").disabled'));
  };
  async function screenshot(filename) {
    const directory = process.env.EKA_PORTFOLIO_SCREENSHOTS;
    if (!directory) return;
    await evaluate("window.scrollTo(0, 0)");
    const frame = await call("Page.captureScreenshot", { format: "png" });
    await writeFile(join(directory, filename), Buffer.from(frame.data, "base64"), { flag: "wx" });
  }

  assert.equal(await evaluate('document.querySelectorAll("#guided-questions button").length'), 7);
  await screenshot(replay ? "replay.png" : "workspace.png");
  await evaluate(`${guide(1)}.focus()`);
  const space = { key: " ", code: "Space", windowsVirtualKeyCode: 32 };
  await call("Input.dispatchKeyEvent", { ...space, type: "keyDown", text: " " });
  await call("Input.dispatchKeyEvent", { ...space, type: "keyUp" });
  assert.match(await evaluate('document.querySelector("#question").value'), /Wix name servers/);
  if (!replay) {
    assert.equal(await evaluate('document.querySelector("#result").dataset.state'), "idle");
    assert.equal(await evaluate('document.activeElement.id'), "question");
    assert.equal(await evaluate('document.querySelector("#data-notices").target'), "_blank");
    await evaluate('document.querySelector("#ask").click()');
  }
  assert.equal(await outcome(), "Answer");
  assert.equal(await evaluate('document.querySelectorAll("#result a").length'), 2);
  assert.equal(await evaluate('document.activeElement.id'), "result");
  await showCitation(0);
  await screenshot(replay ? "replay-evidence.png" : "evidence.png");
  await evaluate('document.querySelector("#source button").click()');
  assert.equal(await evaluate('document.activeElement === document.querySelector("#result a")'), true);

  await evaluate('document.querySelectorAll("#scenarios button")[1].click()');
  assert.equal(await evaluate('document.querySelector("#question").value'), "");
  await choose(2);
  assert.equal(await outcome(), "Answer");
  assert.equal(await evaluate('document.querySelectorAll("#result a").length'), 2);
  await showCitation(1);
  await choose(5);
  assert.equal(await outcome(), "No answer");
  assert.equal(await evaluate('document.querySelector("#result a") === null'), true);

  const verified = { replay, supportCitations: 2, technicalCitations: 2, unsupported: "No answer", keyboard: true };
  if (replay) {
    assert.equal(await evaluate('document.querySelector("#question").readOnly'), true);
    assert.equal(await evaluate('document.querySelector("#role-picker").hidden'), true);
    assert.equal(await evaluate('document.querySelectorAll("#guided-questions button").length'), 6);
  } else {
    await evaluate(`(() => {
      document.querySelectorAll("#scenarios button")[0].click();
      document.querySelector("#question").value =
        "Which organization controls DNS with Wix pointing versus name servers?";
      document.querySelector("#query").requestSubmit();
      return true;
    })()`);
    assert.equal(await outcome(), "Answer");
    assert.equal(await evaluate('document.querySelectorAll("#result a").length'), 2);
    await choose(6);
    assert.equal(await outcome(), "No answer");
    assert.equal(await evaluate('document.querySelector("#result h3").textContent'), "Related search evidence");
    await evaluate('document.querySelectorAll("#scenarios button")[1].click()');
    await choose(6);
    assert.equal(await outcome(), "No answer");
    await evaluate('document.querySelector("#role-picker summary").click()');
    await changeRole("aster-escalation");
    await choose(6);
    assert.equal(await outcome(), "Answer");
    const path = await evaluate('document.querySelector("#result a").getAttribute("href")');
    await showCitation(0);
    await changeRole("aster-operator");
    assert.equal(await evaluate('document.querySelector("#source").hidden'), true);
    const response = await call("Runtime.evaluate", {
      expression: `fetch(${JSON.stringify(path)}, {headers: {"X-EKA-Demo":"browser"}}).then(r => r.status)`,
      awaitPromise: true,
      returnByValue: true,
    });
    assert.equal(response.result.value, 404);
    verified.formerCitation = 404;
  }

  await call("Emulation.setDeviceMetricsOverride", {
    width: 390, height: 844, deviceScaleFactor: 1, mobile: true,
  });
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  await evaluate('document.querySelector("#role-picker").open = false');
  await choose(5);
  assert.equal(await outcome(), "No answer");
  assert.equal(await evaluate("document.documentElement.scrollWidth <= innerWidth"), true);
  if (!replay && process.env.EKA_PORTFOLIO_SCREENSHOTS) {
    await evaluate('document.querySelector("#result").scrollIntoView({ block: "end" })');
    const frame = await call("Page.captureScreenshot", { format: "png" });
    await writeFile(join(process.env.EKA_PORTFOLIO_SCREENSHOTS, "mobile-abstention.png"),
      Buffer.from(frame.data, "base64"), { flag: "wx" });
  }
  verified.mobileWidth = 390;
  console.log(JSON.stringify(verified));
}

export async function checkScale({ call, evaluate, until }) {
  await until(() => evaluate('!document.querySelector("#guide").hidden'));
  assert.match(await evaluate('document.querySelector("#scenario-description").textContent'), /250 reviewed Wix/);
  assert.match(await evaluate('document.querySelector("#suggested-topics").textContent'), /Commerce/);
  await evaluate('document.querySelector("#guided-questions button").click()');
  assert.equal(await evaluate('document.querySelector("#result").dataset.state'), "idle");
  await evaluate('document.querySelector("#ask").click()');
  await until(() => evaluate('document.querySelector("#result").dataset.state === "answered"'));
  assert.equal(await evaluate('document.querySelectorAll("#result a").length'), 1);
  await evaluate('document.querySelector("#result a").click()');
  await until(() => evaluate('!document.querySelector("#source").hidden'));
  assert.match(await evaluate('document.querySelector("#source a").href'), /^https:\/\/support\.wix\.com/);
  assert.equal(await evaluate('document.querySelector("#source a").target'), "_blank");

  const ask = value => evaluate(`
    document.querySelector("#question").value = ${JSON.stringify(value)};
    document.querySelector("#query").requestSubmit();
    true;
  `);
  await evaluate('document.querySelectorAll("#scenarios button")[1].click()');
  assert.match(await evaluate('document.querySelector("#scenario-description").textContent'), /124 reviewed IBM and Open Liberty/);
  await ask("What is the mandatory Open Liberty server configuration file, and how do I enable HTTP access logging for an endpoint?");
  await until(() => evaluate('document.querySelector("#result").dataset.state === "answered"'));
  assert.equal(await evaluate('document.querySelectorAll("#result a").length'), 2);
  await evaluate('document.querySelector("#result a").click()');
  await until(() => evaluate('!document.querySelector("#source").hidden'));
  assert.match(await evaluate('document.querySelector("#source a").href'), /^https:\/\/github\.com\/OpenLiberty\/docs/);
  await ask("Where are the log settings stored for IBM Atlas Extensions 6.0.3.3?");
  await until(() => evaluate('document.querySelector("#result").dataset.state === "answered"'));
  await evaluate('document.querySelector("#result a").click()');
  await until(() => evaluate('!document.querySelector("#source").hidden'));
  assert.match(await evaluate('document.querySelector("#source a").href'), /^https:\/\/www\.ibm\.com/);
  await ask("Where are the log settings stored for IBM Atlas Extensions 5.1.2.3?");
  await until(() => evaluate('document.querySelector("#result").dataset.state === "abstained"'));
  assert.equal(await evaluate('document.querySelector("#source").hidden'), true);
  await call("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  assert.equal(await evaluate("document.documentElement.scrollWidth"), 390);
  console.log("Reviewed-release browser verified product coverage, evidence links, free-form answers and version abstention.");
}
