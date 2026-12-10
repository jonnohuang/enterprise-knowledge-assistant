"use strict";

const form = document.querySelector("#query");
const token = document.querySelector("#credential");
const question = document.querySelector("#question");
const firmware = document.querySelector("#firmware");
const status = document.querySelector("#status");
const result = document.querySelector("#result");
const source = document.querySelector("#source");
const button = form.querySelector("button");
const reasons = {
  ambiguous_firmware: "Specify the appliance firmware and try again.",
  insufficient_evidence: "No matching evidence was found.",
  conflicting_evidence: "The matching sources disagree.",
  unverified_grounding: "The answer could not be verified against its sources.",
};
let pendingEvidence;

const sample = document.querySelector("#sample");
fetch("/demo/samples", { credentials: "omit", cache: "no-store", redirect: "error" })
  .then(response => response.ok ? response.json() : [])
  .then(samples => {
    if (!samples.length) return;
    for (const item of samples) sample.add(new Option(item.label, String(sample.options.length)));
    question.placeholder = samples[0].question;
    firmware.placeholder = samples[0].firmware ?? "";
    sample.addEventListener("change", () => {
      if (!sample.selectedIndex) return;
      const item = samples[sample.selectedIndex - 1];
      question.value = item.question;
      firmware.value = item.firmware ?? "";
    });
    document.querySelector("#sample-picker").hidden = false;
  })
  .catch(() => {});

function node(tag, text, parent) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    headers: { ...options.headers, Authorization: "Bearer " + token.value },
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(body.error?.message || "The request failed.");
  }
  return body;
}

async function showEvidence(event, path) {
  event.preventDefault();
  pendingEvidence?.abort();
  const controller = new AbortController();
  pendingEvidence = controller;
  source.hidden = true;
  source.replaceChildren();
  status.textContent = "Loading evidence…";
  try {
    const item = await request(path, { signal: controller.signal });
    if (controller.signal.aborted) return;
    node("h2", item.title, source);
    node("p", item.section.join(" › ") + " · Lines " + item.start_line + "–" + item.end_line, source);
    node("blockquote", item.excerpt, source);
    source.hidden = false;
    source.focus();
    status.textContent = "";
  } catch (error) {
    if (!controller.signal.aborted) status.textContent = error.message;
  }
}

function renderAnswer(body) {
  if (body.status === "abstained") {
    node("h2", "No answer", result);
    node("p", Object.hasOwn(reasons, body.abstention_reason)
      ? reasons[body.abstention_reason] : "The answer could not be verified.", result);
    return;
  }

  node("h2", "Answer", result);
  const evidence = new Map(body.evidence.map(item => [item.evidence_id, item]));
  for (const claim of body.claims) {
    node("p", claim.text, result);
    const links = node("ul", "", result);
    for (const id of claim.evidence_ids) {
      if (!evidence.has(id) || !/^[a-f0-9]{64}$/.test(id)) continue;
      const path = "/v1/evidence/" + id;
      const link = node("a", evidence.get(id).title, node("li", "", links));
      link.href = path;
      link.addEventListener("click", event => showEvidence(event, path));
    }
  }
}

form.addEventListener("submit", async event => {
  event.preventDefault();
  pendingEvidence?.abort();
  result.replaceChildren();
  source.replaceChildren();
  source.hidden = true;
  const body = { question: question.value.trim() };
  if (firmware.value.trim()) body.firmware = firmware.value.trim();
  button.disabled = true;
  status.textContent = "Checking evidence…";
  try {
    renderAnswer(await request("/v1/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }));
    status.textContent = "";
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
