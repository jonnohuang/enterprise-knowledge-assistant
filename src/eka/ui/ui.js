"use strict";

const form = document.querySelector("#query");
const token = document.querySelector("#credential");
const question = document.querySelector("#question");
const firmware = document.querySelector("#firmware");
const status = document.querySelector("#status");
const result = document.querySelector("#result");
const source = document.querySelector("#source");
const button = document.querySelector("#ask");
const role = document.querySelector("#demo-role");
const sample = document.querySelector("#sample");
const scenarios = document.querySelector("#scenarios");
const guided = document.querySelector("#guided-questions");
const consent = document.querySelector("#external-consent");
const modes = {
  offline: ["Offline demo", "Ask in your own words or try a guided example. The desk checks what the retrieved sources support."],
  replay: ["Interactive recorded demo", "Explore saved answers and citations from an offline EKA run."],
  hosted: ["Experimental hosted inference", "Choose a reviewed question. Other wording is blocked before any provider request."],
  "hosted-free-form": ["Private live AI", "Ask a Wix or IBM support question in your own words or try a guided example."],
};
const reasons = {
  ambiguous_firmware: "Specify the appliance firmware and try again.",
  insufficient_evidence: "No matching evidence was found.",
  conflicting_evidence: "The matching sources disagree.",
  unverified_grounding: "The answer could not be verified against its sources.",
};
let pendingEvidence;
let browserSession = true;
let bearerBrowser = false;
let portfolio = false;
let mode = "offline";
let activeRole;
let externalDisclosure;

function node(tag, text, parent) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

function setBusy(busy) {
  button.disabled = busy;
  role.disabled = busy;
  for (const control of document.querySelectorAll("#scenarios button, #guided-questions button")) {
    control.disabled = busy;
  }
}

function setMode(value) {
  mode = value;
  const [label, description] = modes[mode];
  document.querySelector("#mode").textContent = label;
  document.querySelector("#mode-description").textContent = description;
}

function showProfile(profile) {
  const element = document.querySelector("#model-description");
  const generation = profile.generation
    ? "Configured LLM " + profile.generation + " (" + profile.generation_provider + ")"
    : "Deterministic passage selection";
  element.textContent = generation + " · Embeddings " + profile.embedding
    + " (" + profile.dimensions + " dimensions) · " + profile.store;
  element.hidden = false;
}

async function request(path, options = {}) {
  if (window.ekaPreview) return window.ekaPreview(path, options);
  const response = await fetch(path, {
    ...options,
    cache: "no-store",
    credentials: browserSession ? "same-origin" : "omit",
    redirect: "error",
    headers: {
      ...options.headers,
      ...(browserSession ? { "X-EKA-Demo": "browser" } : bearerBrowser
        ? { "X-EKA-Access": token.value, ...(externalDisclosure ? { "X-EKA-Demo": "browser" } : {}) }
        : { Authorization: "Bearer " + token.value }),
    },
  });
  const body = await response.json();
  if (!response.ok) {
    const message = browserSession && response.status === 401
      ? "Your demo session has expired. Reload the page to continue."
      : body.error?.message || "The request failed.";
    throw Object.assign(new Error(message), { status: response.status });
  }
  return body;
}

function highlight(example) {
  for (const control of guided.querySelectorAll("button")) {
    control.classList.toggle("is-selected", control === example);
  }
}

function renderGuide(data) {
  function selectScenario(scenario, selected) {
    for (const control of scenarios.querySelectorAll("button")) {
      control.setAttribute("aria-pressed", String(control === selected));
    }
    document.querySelector("#scenario-description").textContent = scenario.description;
    const dataset = document.querySelector("#dataset-link");
    dataset.textContent = scenario.source;
    dataset.href = scenario.source_url;
    const topics = document.querySelector("#suggested-topics");
    topics.textContent = scenario.topics ? "Topics: " + scenario.topics.join(" · ") : "";
    topics.hidden = !scenario.topics;
    guided.replaceChildren();
    question.value = "";
    idleAnswer();
    for (const example of scenario.questions) {
      const action = node("button", example.label, node("li", "", guided));
      action.type = "button";
      if (example.kind) node("small", example.kind, action);
      action.addEventListener("click", () => {
        highlight(action);
        question.value = example.question;
        form.requestSubmit();
      });
    }
  }

  for (const scenario of data.scenarios) {
    const control = node("button", scenario.title, scenarios);
    control.type = "button";
    control.setAttribute("aria-pressed", "false");
    control.addEventListener("click", () => selectScenario(scenario, control));
  }
  selectScenario(data.scenarios[0], scenarios.firstElementChild);
  document.querySelector("#guide").hidden = false;
  document.querySelector("#firmware-field").hidden = true;
  document.querySelector("#role-hint").hidden = mode !== "offline";
  if (mode === "replay") {
    question.readOnly = true;
    question.placeholder = "Choose a guided question";
  }
  if (mode === "hosted") question.placeholder = "Choose an approved question";
  const sourceTerms = document.querySelector("#source-terms");
  if (sourceTerms) document.querySelector("#data-notices").addEventListener("click", () => {
    sourceTerms.open = true;
  });
}

async function initialize() {
  try {
    try {
      let session = await request("/demo/session");
      if (!session.role) session = await request("/demo/session", { method: "POST" });
      activeRole = session.role;
      for (const item of session.roles) node("option", item.label, role).value = item.id;
      role.value = activeRole;
      document.querySelector("#role-picker").hidden = session.roles.length < 2;
    } catch (error) {
      if (error.status !== 404) throw error;
      browserSession = false;
      token.required = true;
      document.querySelector("#manual-access").hidden = false;
    }
    const [data, profile] = await Promise.all([request("/demo/samples"), request("/demo/profile")]);
    portfolio = !Array.isArray(data);
    bearerBrowser = portfolio && data.bearer_browser;
    externalDisclosure = portfolio && data.external_consent;
    if (externalDisclosure) {
      document.querySelector("#external-processing").hidden = false;
      document.querySelector('label[for="credential"]').textContent = "Private access token";
      consent.required = true;
      question.maxLength = data.max_question;
    }
    document.querySelector("#input-note").hidden = window.ekaPreview !== undefined;
    setMode(window.ekaPreview ? "replay" : (portfolio ? data.mode : data[0]?.mode) ?? "offline");
    showProfile(profile);
    if (portfolio) {
      renderGuide(data);
    } else if (data.length) {
      if (mode === "replay") document.querySelector("#mode-description").textContent =
        "Static replay of synthetic offline results. Roles illustrate access rules. All replay data is public.";
      for (const item of data) node("option", item.label, sample);
      sample.addEventListener("change", () => {
        const item = data[sample.selectedIndex - 1];
        if (!item) return;
        question.value = item.question;
        firmware.value = item.firmware ?? "";
      });
      document.querySelector("#sample-picker").hidden = false;
    }
    setBusy(false);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function showEvidence(event, path) {
  event.preventDefault();
  const citation = event.currentTarget;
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
    const location = item.start_line === item.end_line
      ? "Line " + item.start_line : "Lines " + item.start_line + "–" + item.end_line;
    node("p", [...item.section, location].join(" · "), source);
    node("blockquote", item.excerpt, source);
    const back = node("button", "Back to citation", source);
    back.type = "button";
    back.addEventListener("click", () => citation.focus());
    source.hidden = false;
    source.focus();
    status.textContent = "";
  } catch (error) {
    if (!controller.signal.aborted) status.textContent = error.message;
  }
}

function renderAnswer(body) {
  result.replaceChildren();
  result.dataset.state = body.status;
  if (body.status === "abstained") {
    node("h2", "No answer", result);
    node("p", Object.hasOwn(reasons, body.abstention_reason)
      ? reasons[body.abstention_reason] : "The answer could not be verified.", result);
    if (portfolio) node("p", "Check the source directly or pass this question to a support specialist.", result);
    if (body.related?.length) {
      node("h3", "Related search evidence", result);
      const related = node("ul", "", result);
      for (const item of body.related) {
        const link = node("a", item.title, node("li", "", related));
        const path = "/demo/evidence/" + encodeURIComponent(item.evidence_id);
        link.href = path;
        link.addEventListener("click", event => showEvidence(event, path));
      }
    }
    return;
  }

  node("h2", "Answer", result);
  const evidence = new Map(body.evidence.map(item => [item.evidence_id, item]));
  for (const claim of body.claims) {
    node("p", claim.text, result);
    const links = node("ul", "", result);
    for (const id of claim.evidence_ids) {
      if (!evidence.has(id) || !/^[a-f0-9]{64}$/.test(id)) continue;
      const path = ((browserSession || bearerBrowser) ? "/demo/evidence/" : "/v1/evidence/") + id;
      const link = node("a", evidence.get(id).title, node("li", "", links));
      link.href = window.ekaPreview ? "#source" : path;
      link.addEventListener("click", event => showEvidence(event, path));
    }
  }
}

function idleAnswer() {
  pendingEvidence?.abort();
  source.replaceChildren();
  source.hidden = true;
  result.replaceChildren();
  result.dataset.state = "idle";
  node("h2", "Answer and evidence", result);
  node("p", "Ask a question to see the answer, open its citations, or see why EKA abstained.", result);
  status.textContent = "";
}

role.addEventListener("change", async () => {
  idleAnswer();
  setBusy(true);
  try {
    const session = await request("/demo/session?role=" + encodeURIComponent(role.value), { method: "POST" });
    activeRole = session.role;
    status.textContent = "Role changed to " + role.selectedOptions[0].textContent + ". Ask again to check access.";
  } catch (error) {
    role.value = activeRole;
    status.textContent = error.message;
  } finally {
    setBusy(false);
    role.focus();
  }
});

question.addEventListener("input", () => highlight(null));

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (button.disabled) return;
  idleAnswer();
  const body = { question: question.value.trim() };
  if (firmware.value.trim()) body.firmware = firmware.value.trim();
  setBusy(true);
  status.textContent = "Checking evidence…";
  try {
    const answer = await request((browserSession || bearerBrowser) ? "/demo/query" : "/v1/query", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(externalDisclosure && consent.checked
          ? { "X-EKA-Inference-Consent": externalDisclosure } : {}),
      },
      body: JSON.stringify(body),
    });
    renderAnswer(answer);
    status.textContent = "";
    result.focus();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    setBusy(false);
  }
});

idleAnswer();
initialize();
