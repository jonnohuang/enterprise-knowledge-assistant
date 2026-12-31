"use strict";

const form = document.querySelector("#query");
const token = document.querySelector("#credential");
const question = document.querySelector("#question");
const firmware = document.querySelector("#firmware");
const status = document.querySelector("#status");
const result = document.querySelector("#result");
const transcript = document.querySelector("#conversation-history");
const source = document.querySelector("#source");
const button = document.querySelector("#ask");
const clearQuestion = document.querySelector("#clear-question");
const followUpMode = document.querySelector("#follow-up-mode");
const cancelFollowUp = document.querySelector("#cancel-follow-up");
const queryCapacity = document.querySelector("#query-capacity");
const newConversation = document.querySelector("#new-conversation");
const signOut = document.querySelector("#sign-out");
const role = document.querySelector("#demo-role");
const sample = document.querySelector("#sample");
const scenarios = document.querySelector("#scenarios");
const guided = document.querySelector("#guided-questions");
const consent = document.querySelector("#external-consent");
const signIn = document.querySelector("#sign-in");
const access = document.querySelector("#manual-access");
const usage = document.querySelector("#live-usage");
const modes = {
  offline: ["Offline demo", "Ask in your own words or try a guided example. The desk checks what the retrieved sources support."],
  replay: ["Interactive recorded demo", "Explore saved answers and citations from an offline EKA run."],
  hosted: ["Experimental hosted inference", "Choose a reviewed question. Other wording is blocked before any provider request."],
  "hosted-free-form": ["Private live AI", "Ask a Wix or IBM support question in your own words or try a guided example."],
  "knowledge-local-rag": ["Local AI knowledge assistant", "The local model checks authorized sources. An answer can take a few minutes."],
  "knowledge-offline": ["Offline knowledge assistant", "Local search and deterministic excerpts. No external inference."],
  "knowledge-simulated": ["Simulated knowledge assistant", "Local search with simulated generation. No external inference."],
  "knowledge-framework-recording": ["Framework recording", "Ask a question from the selected profile using offline recordings."],
  "knowledge-framework-gemini": ["Private framework assistant", "Choose a knowledge profile and grant Gemini processing for that profile."],
  "knowledge-gemini": ["Private knowledge assistant", "Choose a knowledge profile. Enable Gemini to generate a cited answer from reviewed public sources."],
  "knowledge-anthropic": ["Private knowledge assistant", "Choose a knowledge profile. Enable Anthropic to generate a cited answer from reviewed public sources."],
  "knowledge-live": ["Private live Gemini", "Gemini processes your question and authorized passages with your consent."],
};
const browserRequestTimeoutMs = 12_000;
const browserQueryTimeoutMs = 65_000; // Allow the hosted endpoint's 60-second deadline to respond.
const reasons = {
  ambiguous_firmware: "Specify the appliance firmware and try again.",
  insufficient_evidence: "No matching evidence was found.",
  conflicting_evidence: "The matching sources disagree.",
  unverified_grounding: "The answer could not be verified against its sources.",
};
let pendingEvidence;
let queryUsageRefresh;
let browserSession = true;
let bearerBrowser = false;
let portfolio = false;
let mode = "offline";
let activeRole;
let externalDisclosure;
let busy = true;
let liveAccess;
let lastSuccessful;
let knowledgeProfile;
let providerProcessing = true;
let optionalConsent = false;
let scopedConsent = false;
let followUp;
let conversationReset = false;
let naturalConversation = false;
let conversationKey;
let conversationExpiry;

function clearConversation() {
  conversationKey = naturalConversation ? crypto.randomUUID() : undefined;
  transcript.replaceChildren();
  transcript.hidden = true;
  idleAnswer();
}

function archiveTurn() {
  if (!naturalConversation || result.dataset.state === "idle") return;
  const turn = node("article", "", transcript);
  turn.className = "card answer";
  turn.append(...result.childNodes);
  transcript.hidden = false;
}

function labelTurn(value) {
  const label = node("p", value, result);
  label.className = "conversation-question";
  result.prepend(label);
}

function node(tag, text, parent) {
  const element = document.createElement(tag);
  element.textContent = text;
  parent.append(element);
  return element;
}

function updateAsk() {
  followUpMode.hidden = !followUp;
  cancelFollowUp.disabled = busy;
  let capacity = "";
  if (scopedConsent && liveAccess) {
    if (liveAccess.resource_based) {
      capacity = {
        spend_limit: "The remaining budget cannot cover another question.",
        unknown_usage: "Testing is paused because provider usage could not be reconciled.",
        quota: "The provider quota cannot cover another question.",
        exhausted: "The remaining provider starts cannot cover another question.",
      }[liveAccess.capacity_reason] || "";
    } else if (liveAccess.remaining_queries === 0) capacity = "Question limit reached for this session.";
    else if (liveAccess.remaining < liveAccess.typical_attempts) {
      capacity = "There is not enough capacity for another question.";
    }
  }
  queryCapacity.textContent = capacity
    || (queryUsageRefresh && scopedConsent ? "Checking remaining question capacity…" : "");
  queryCapacity.hidden = !queryCapacity.textContent;
  clearQuestion.hidden = question.readOnly;
  clearQuestion.disabled = busy || !question.value;
  newConversation.hidden = !conversationReset;
  newConversation.disabled = busy || !liveAccess;
  signOut.hidden = !conversationReset || !liveAccess;
  signOut.disabled = busy;
  if (scopedConsent) {
    button.disabled = busy || Boolean(queryUsageRefresh) || !liveAccess?.consent || Boolean(capacity);
    return;
  }
  button.disabled = busy || Boolean(queryUsageRefresh) || Boolean(externalDisclosure && (
    !liveAccess || (providerProcessing && (
      (!optionalConsent || consent.checked) && (
        liveAccess.remaining < liveAccess.typical_attempts || normalizedQuestion() === lastSuccessful
      )
    ))
  ));
}

function normalizedQuestion() {
  return question.value.trim().replace(/\s+/g, " ").toLowerCase();
}

function setBusy(value) {
  busy = value;
  updateAsk();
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
  const timeoutMs = path === "/demo/query" || path === "/v1/query"
    ? (mode === "knowledge-local-rag" && path === "/demo/query" ? 180_000 : browserQueryTimeoutMs)
    : browserRequestTimeoutMs;
  const controller = new AbortController();
  const cancel = () => controller.abort(options.signal.reason);
  if (options.signal?.aborted) cancel();
  else options.signal?.addEventListener("abort", cancel, { once: true });
  const timer = window.setTimeout(() => controller.abort(new DOMException(
    mode === "knowledge-local-rag" ? "The local answer timed out. Try a shorter question."
      : "The request timed out. Check your connection and live usage before retrying.",
    "TimeoutError",
  )), timeoutMs);
  try {
    const response = await fetch(path, {
      ...options,
      signal: controller.signal,
      cache: "no-store",
      credentials: browserSession || externalDisclosure ? "same-origin" : "omit",
      redirect: "error",
      headers: {
        ...options.headers,
        ...((options.profile || knowledgeProfile) ? { "X-EKA-Profile": options.profile || knowledgeProfile } : {}),
        ...(browserSession || externalDisclosure ? { "X-EKA-Demo": "browser" } : bearerBrowser
          ? { "X-EKA-Access": token.value }
          : { Authorization: "Bearer " + token.value }),
      },
    });
    const body = await response.json();
    if (!response.ok) {
      let message = body.error?.message || "The request failed.";
      if (response.status === 401 && path === "/demo/access") {
        message = "The private access token was rejected. Copy the current token and sign in again.";
      } else if (response.status === 401 && externalDisclosure) {
        message = "Your private browser session expired. Sign in again.";
      } else if (response.status === 401 && browserSession) {
        message = mode === "knowledge-local-rag" && path.startsWith("/demo/evidence/")
          ? "Your local session expired. Reload the page and ask the question again to reopen citations."
          : "Your demo session has expired. Reload the page to continue.";
      }
      throw Object.assign(new Error(message), { status: response.status });
    }
    return body;
  } finally {
    window.clearTimeout(timer);
    options.signal?.removeEventListener("abort", cancel);
  }
}

function showUsage(data) {
  if (scopedConsent && data?.profile && data.profile !== knowledgeProfile) return;
  liveAccess = data;
  if (naturalConversation) {
    clearTimeout(conversationExpiry);
    if (!data?.consent) clearConversation();
    else conversationExpiry = setTimeout(() => {
      clearConversation();
      showUsage(null);
    }, Math.max(0, new Date(data.consent_expires_at || data.expires_at) - Date.now()));
  }
  access.hidden = Boolean(data);
  usage.hidden = !data;
  if (scopedConsent) {
    consent.checked = Boolean(data?.consent);
    consent.disabled = !data;
  }
  if (data) {
    const pacific = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/Los_Angeles", month: "short", day: "numeric",
      hour: "numeric", minute: "2-digit", timeZoneName: "short",
    });
    const expiry = pacific.format(new Date(data.expires_at));
    const timing = data.reset_at
      ? "Daily attempts reset " + pacific.format(new Date(data.reset_at)) + ". Grant expires " + expiry + "."
      : "Grant expires " + expiry + ".";
    const exhausted = data.remaining < data.typical_attempts;
    const label = data.execution === "simulated" ? "Simulated allowance" : "Live usage";
    if (data.resource_based) {
      const spend = new Intl.NumberFormat("en-US", {
        style: "currency", currency: "USD", maximumFractionDigits: 9,
      }).format(data.accounted_nano_usd / 1e9);
      usage.textContent = data.admissions + " admissions · " + data.bound_queries
        + " bound questions · " + data.provider_starts + " provider starts · " + spend
        + " accounted, including any holds. "
        + (Number.isInteger(data.remaining_provider_starts)
          ? data.remaining_provider_starts + " provider starts remaining. " : "")
        + timing;
    } else if (Number.isInteger(data.remaining_queries) && Number.isInteger(data.remaining_attempts)) {
      const starts = data.execution === "simulated" ? "recorded starts" : "provider starts";
      usage.textContent = data.remaining_queries + " questions remaining · "
        + data.remaining_attempts + " " + starts + " remaining. " + timing;
    } else {
      usage.textContent = label + " · " + data.remaining + " provider attempts remaining. A question usually uses "
        + data.typical_attempts + ". " + (exhausted ? "There are too few attempts for another question. " : "") + timing;
    }
  }
  updateAsk();
}

async function refreshUsage(signal) {
  try {
    const data = await request("/demo/usage", { signal });
    if (!signal?.aborted) showUsage(data);
  } catch (error) {
    if (signal?.aborted) return;
    showUsage(null);
    if (error.status !== 401) status.textContent = error.message;
  }
}

function cancelQueryUsage() {
  queryUsageRefresh?.abort();
  queryUsageRefresh = undefined;
}

function highlight(example) {
  for (const control of guided.querySelectorAll("button")) {
    control.classList.toggle("is-selected", control === example);
  }
}

function renderGuide(data) {
  if (!data.scenarios.length) return;
  function selectScenario(scenario, selected) {
    followUp = undefined;
    const changeProcessingScope = scopedConsent && liveAccess && scenario.id !== knowledgeProfile;
    if (mode.startsWith("knowledge-")) {
      knowledgeProfile = scenario.id;
      question.placeholder = scenario.placeholder;
      if (scenario.execution) {
        setMode("knowledge-" + scenario.execution);
        providerProcessing = scenario.provider_processing;
        document.querySelector("#external-processing").hidden = !providerProcessing;
        consent.required = providerProcessing && !optionalConsent;
        consent.checked = false;
        lastSuccessful = undefined;
        showProfile(scenario.profile);
      }
    }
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
    document.querySelector("#guided-hint").hidden = mode === "replay" || !scenario.questions.length;
    question.value = "";
    clearConversation();
    updateAsk();
    for (const example of scenario.questions) {
      const action = node("button", example.label, node("li", "", guided));
      action.type = "button";
      if (example.kind) node("small", example.kind, action);
      action.addEventListener("click", () => {
        followUp = undefined;
        highlight(action);
        question.value = example.question;
        if (mode === "replay") form.requestSubmit();
        else {
          if (!naturalConversation) idleAnswer();
          updateAsk();
          question.focus();
        }
      });
    }
    if (changeProcessingScope) {
      cancelQueryUsage();
      consent.checked = false;
      consent.disabled = true;
      setBusy(true);
      refreshUsage().finally(() => setBusy(false));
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
    document.querySelector("#question-label").textContent = "Selected question";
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
    optionalConsent = Boolean(data.consent_optional);
    scopedConsent = Boolean(data.recording_consent || data.framework_consent);
    conversationReset = Boolean(data.conversation_reset);
    naturalConversation = Boolean(data.natural_conversation);
    if (data.recording_consent) {
      document.querySelector("#consent-text").textContent =
        data.scenarios.length === 1 ? "Allow this session to use local recordings for synthetic badge questions."
          : "Allow this session to use offline recordings for the selected knowledge profile.";
    }
    if (data.framework_consent && !data.recording_consent) {
      document.querySelector("#consent-text").textContent =
        "Allow " + data.provider_name + " to process questions and authorized public excerpts for the selected profile.";
    } else if (optionalConsent) {
      document.querySelector("#consent-text").textContent =
        "Use " + data.provider_name + " for this question. This sends the question and relevant reviewed public excerpts.";
    }
    if (externalDisclosure) {
      document.querySelector("#external-processing").hidden = false;
      document.querySelector('label[for="credential"]').textContent = "Private access token";
      token.required = false;
      signIn.hidden = false;
      if (data.mode.startsWith("knowledge-")) signIn.disabled = true;
      consent.required = !optionalConsent;
      question.maxLength = data.max_question;
      const hint = document.querySelector("#own-question-hint");
      hint.textContent = "Use your own words about a listed topic. Name the product or task. EKA will say when the reviewed sources cannot answer.";
      hint.hidden = false;
      document.querySelector("#input-note").textContent = "Use a general support question. Leave out personal details, account IDs, logs and credentials.";
    }
    document.querySelector("#input-note").hidden = window.ekaPreview !== undefined;
    setMode(window.ekaPreview ? "replay" : (portfolio ? data.mode : data[0]?.mode) ?? "offline");
    if (mode.startsWith("knowledge-")) {
      document.querySelector("#input-note").textContent = "Ask a general question. Leave out personal details, account IDs and credentials.";
      document.querySelector("#guide-title").textContent = "Knowledge profiles";
      document.querySelector("#scenarios").setAttribute("aria-label", "Knowledge profile");
      document.querySelector("#own-question-hint").hidden = true;
    }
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
    if (externalDisclosure) {
      await refreshUsage();
      signIn.disabled = false;
    }
    setBusy(false);
  } catch (error) {
    status.textContent = error.message;
  }
}

async function showEvidence(event, path, profile = knowledgeProfile) {
  event.preventDefault();
  const citation = event.currentTarget;
  pendingEvidence?.abort();
  const controller = new AbortController();
  pendingEvidence = controller;
  source.hidden = true;
  source.replaceChildren();
  status.textContent = "Loading evidence…";
  try {
    const item = await request(path, { signal: controller.signal, profile });
    if (controller.signal.aborted) return;
    node("h2", item.title, source);
    const location = item.start_line === item.end_line
      ? "Line " + item.start_line : "Lines " + item.start_line + "–" + item.end_line;
    node("p", [...item.section, location].join(" · "), source);
    if (item.source_license) {
      const scopes = { "us-employee": "US employee policy", global: "Global guidance", public: "Public support article" };
      const attribution = node("p", [scopes[item.source_scope], item.source_attribution].filter(Boolean).join(" · "), source);
      if (attribution.textContent) attribution.append(" · ");
      const license = node("a", item.source_license, attribution);
      license.href = item.source_license === "CC BY-SA 4.0"
        ? "https://creativecommons.org/licenses/by-sa/4.0/"
        : "/data-notices.txt";
      license.target = "_blank";
      license.rel = "noopener noreferrer";
    }
    if (item.source_revision) node("p", "Source revision " + item.source_revision, source);
    if (item.source_modifications) node("p", "Modifications — " + item.source_modifications, source);
    node("blockquote", item.excerpt, source);
    if (item.original_source && item.original_source.startsWith("https://")) {
      const origin = node("a", "Original public source", node("p", "", source));
      origin.href = item.original_source;
      origin.target = "_blank";
      origin.rel = "noopener noreferrer";
    }
    const back = node("button", "Back to citation", source);
    back.type = "button";
    back.addEventListener("click", () => citation.focus());
    source.hidden = false;
    source.focus();
    source.scrollIntoView({ block: "nearest" });
    status.textContent = "";
  } catch (error) {
    if (!controller.signal.aborted) status.textContent = error.message;
  }
}

function renderAnswer(body) {
  renderClaims(body);
  if (body.follow_up_available && !naturalConversation) {
    const follow = node("button", "Ask a follow-up", result);
    follow.id = "answer-follow-up";
    follow.type = "button";
    follow.className = "secondary";
    follow.addEventListener("click", () => {
      followUp = body.request_id;
      updateAsk();
      question.focus();
    });
  }
  if (!body.answer_details) return;
  const details = node("details", "", result);
  details.className = "answer-details";
  node("summary", "Answer details", details);
  const values = body.answer_details;
  const groundedRecording = values.execution === "framework-grounded-recording";
  const groundedExecution = groundedRecording || values.execution === "framework-grounded-vertex-live";
  const stageLabel = groundedRecording ? "Recorded" : "Provider";
  if (body.outcome === "partial" || body.status === "abstained") {
    const coverage = values.material_coverage;
    if (Array.isArray(coverage)) {
      const labels = {
        supported: "supported", partial: "partly supported", unsupported: "no support in the reviewed sources",
        uncertain: "could not verify", conflict: "sources conflict",
      };
      node("h3", "Question coverage", result);
      const list = node("ol", "", result);
      for (const [index, item] of coverage.entries()) {
        const label = values.material_parts?.[index] || "Part " + (index + 1);
        const state = Object.hasOwn(labels, item) ? labels[item] : labels.uncertain;
        node("li", label + " — " + state, list);
      }
    }
  }
  const fields = [
    ["Execution", values.execution], ["Outcome", body.outcome],
    ["Embedding model", values.embedding_model], ["Generation model", values.generation_model],
    ["Provider embedding version", values.embedding_model_version], ["Provider finish reason", values.finish_reason],
    ["Planned Gemini route", values.planned_model], ["Planned thinking level", values.thinking_level],
    ["Route reason", values.routing_reason],
    ...(values.execution === "local-rag" && values.query_parts ? [
      ["Question parts with verified evidence", (values.supported_parts ?? 0) + " of " + values.query_parts],
      ["Corrective retrieval rounds", values.corrective_rounds],
    ] : []),
    ["Authorized candidates", values.authorized_candidates], ["Context passages", values.passages_used],
    ["Provider input tokens", values.input_tokens], ["Provider output tokens", values.output_tokens],
    [groundedRecording ? "Recorded embedding input tokens" : "Provider embedding tokens", values.embedding_input_tokens],
    ["Provider thinking tokens", values.thinking_tokens], ["Estimated cost (USD)", values.estimated_cost_usd],
    ["Unsettled reservation (USD)", values.reserved_cost_usd],
    ["Accounting", values.accounting], ["Retrieval (ms)", values.retrieval_ms],
    ["Embedding wire (ms)", values.embedding_ms],
    ["Generation wire (ms)", values.generation_ms], ["Verification wire (ms)", values.verification_ms],
    ["Total (ms)", values.total_ms],
    ...(groundedExecution ? [
      [stageLabel + " stage starts", values.stage_starts],
      [stageLabel + " synthesis input tokens", values.generation_input_tokens],
      [stageLabel + " synthesis output tokens", values.generation_output_tokens],
      [stageLabel + " verification input tokens", values.verification_input_tokens],
      [stageLabel + " verification output tokens", values.verification_output_tokens],
    ] : []),
    ["Citation integrity", values.citation_integrity],
    ...(values.answer_style ? [["Answer wording", values.answer_style], ["Checked statements", values.checked_statements]] : []),
  ];
  const list = node("dl", "", details);
  for (const [label, value] of fields) {
    if ((groundedExecution || values.execution === "local-rag") && value == null) continue;
    node("dt", label, list);
    node("dd", value ?? "Unavailable", list);
  }
}

function renderClaims(body) {
  result.replaceChildren();
  if (body.outcome === "clarified") {
    result.dataset.state = "clarified";
    node("h2", "A quick clarification", result);
    node("p", body.message, result);
    return;
  }
  result.dataset.state = body.status;
  if (body.status === "abstained") {
    node("h2", "No answer", result);
    node("p", body.message ?? (Object.hasOwn(reasons, body.abstention_reason)
      ? reasons[body.abstention_reason] : "The answer could not be verified."), result);
    if (portfolio && !body.message) node("p", "Check the source directly or pass this question to a support specialist.", result);
    const references = body.related?.length ? body.related : body.evidence;
    if (references?.length) {
      node("h3", "Related search evidence", result);
      const related = node("ul", "", result);
      for (const item of references) {
        const link = node("a", item.title, node("li", "", related));
        const path = "/demo/evidence/" + encodeURIComponent(item.evidence_id);
        const profile = knowledgeProfile;
        link.href = profile ? "#source" : path;
        link.addEventListener("click", event => showEvidence(event, path, profile));
      }
    }
    return;
  }

  const partial = body.outcome === "partial";
  node("h2", partial ? "Partial answer" : "Answer", result);
  const evidence = new Map(body.evidence.map(item => [item.evidence_id, item]));
  if (body.answer_details?.answer_style) {
    const numbers = new Map();
    for (const claim of body.claims) {
      const lines = claim.text.split("\n").map(line => line.trim()).filter(Boolean);
      let list;
      let tail;
      for (const line of lines) {
        const item = line.match(/^(\d+[.)]|[-*+])\s+(.+)$/);
        if (item) {
          const tag = /^\d/.test(item[1]) ? "ol" : "ul";
          if (list?.localName !== tag) {
            list = node(tag, "", result);
            list.className = "answer-steps";
          }
          tail = node("li", item[2], list);
        } else {
          list = undefined;
          tail = node("p", line, result);
        }
      }
      if (!tail) continue;
      for (const id of claim.evidence_ids) {
        if (!evidence.has(id) || !/^[a-f0-9]{64}$/.test(id)) continue;
        if (!numbers.has(id)) numbers.set(id, numbers.size + 1);
        const link = addCitation(tail, id, "[" + numbers.get(id) + "]");
        link.className = "claim-source";
        link.setAttribute("aria-label", "Source " + numbers.get(id) + " · " + evidence.get(id).title);
      }
    }
    if (body.message) node("p", body.message, result);
    return;
  }
  if (body.message) node("p", body.message, result);
  for (const claim of body.claims) {
    if (externalDisclosure && claim.evidence_ids.length === 1) {
      const item = evidence.get(claim.evidence_ids[0]);
      if (item) node("h3", item.section.at(-1) || item.title, result);
    }
    node("p", claim.text, result);
    const links = node("ul", "", result);
    for (const id of claim.evidence_ids) {
      if (!evidence.has(id) || !/^[a-f0-9]{64}$/.test(id)) continue;
      addCitation(node("li", "", links), id, evidence.get(id).title);
    }
  }
}

function addCitation(parent, id, label) {
  const path = ((browserSession || bearerBrowser) ? "/demo/evidence/" : "/v1/evidence/") + id;
  const link = node("a", label, parent);
  const profile = knowledgeProfile;
  link.href = window.ekaPreview || profile ? "#source" : path;
  link.addEventListener("click", event => showEvidence(event, path, profile));
  return link;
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

consent.addEventListener("change", async () => {
  if (!scopedConsent) {
    updateAsk();
    return;
  }
  cancelQueryUsage();
  consent.disabled = true;
  button.disabled = true;
  if (!consent.checked) {
    followUp = undefined;
    if (naturalConversation) clearConversation();
  }
  try {
    showUsage(await request("/demo/consent?grant=" + consent.checked, {
      method: "POST", headers: { "X-EKA-Processing-Scope": externalDisclosure },
    }));
  } catch (error) {
    await refreshUsage();
    status.textContent = error.message;
  }
});

newConversation.addEventListener("click", async () => {
  followUp = undefined;
  result.querySelector("#answer-follow-up")?.remove();
  if (naturalConversation) clearConversation();
  setBusy(true);
  try {
    await request("/demo/conversation/reset", { method: "POST" });
    if (naturalConversation) {
      question.value = "";
      highlight(null);
      status.textContent = "Started a new conversation.";
    } else {
      idleAnswer();
      status.textContent = "Started a new conversation. Your draft is unchanged.";
    }
  } catch {
    status.textContent = "Could not reset the conversation. Your next question will be standalone.";
  } finally {
    setBusy(false);
    question.focus();
  }
});

signOut.addEventListener("click", async () => {
  cancelQueryUsage();
  setBusy(true);
  try {
    await request("/demo/logout", { method: "POST" });
    followUp = undefined;
    question.value = "";
    clearConversation();
    showUsage(null);
    status.textContent = "Signed out.";
  } catch (error) {
    await refreshUsage();
    status.textContent = error.message;
  } finally {
    setBusy(false);
  }
});

cancelFollowUp.addEventListener("click", () => {
  followUp = undefined;
  updateAsk();
  question.focus();
});

clearQuestion.addEventListener("click", () => {
  question.value = "";
  highlight(null);
  updateAsk();
  question.focus();
});

question.addEventListener("input", () => {
  highlight(null);
  updateAsk();
});

signIn.addEventListener("click", async () => {
  const value = token.value.trim();
  if (!value || signIn.disabled) return;
  signIn.disabled = true;
  status.textContent = "Signing in…";
  try {
    showUsage(await request("/demo/access", {
      method: "POST", headers: { "X-EKA-Access": value },
    }));
    status.textContent = "Signed in for this browser session.";
    question.focus();
  } catch (error) {
    status.textContent = error.message;
  } finally {
    token.value = "";
    signIn.disabled = false;
  }
});

token.addEventListener("keydown", event => {
  if (externalDisclosure && event.key === "Enter") {
    event.preventDefault();
    signIn.click();
  }
});

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (button.disabled) return;
  archiveTurn();
  idleAnswer();
  const body = { question: question.value.trim() };
  const turnKey = conversationKey;
  if (naturalConversation) {
    question.value = "";
    highlight(null);
  }
  const reference = followUp;
  followUp = undefined;
  if (firmware.value.trim()) body.firmware = firmware.value.trim();
  setBusy(true);
  status.textContent = mode === "knowledge-local-rag"
    ? "Checking local sources and drafting an answer…" : "Checking evidence…";
  try {
    const answer = await request((browserSession || bearerBrowser) ? "/demo/query" : "/v1/query", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...(reference ? { "X-EKA-Follow-Up": reference } : {}),
        ...(turnKey ? { "X-EKA-Conversation": turnKey } : {}),
        ...(externalDisclosure && !scopedConsent && providerProcessing && consent.checked
          ? { "X-EKA-Inference-Consent": externalDisclosure } : {}),
      },
      body: JSON.stringify(body),
    });
    if (turnKey !== conversationKey) return;
    renderAnswer(answer);
    if (naturalConversation) labelTurn(body.question);
    if (externalDisclosure && !scopedConsent && (!optionalConsent || consent.checked)) {
      lastSuccessful = body.question.replace(/\s+/g, " ").toLowerCase();
    }
    if (optionalConsent) consent.checked = false;
    status.textContent = "";
    result.focus();
  } catch (error) {
    if (turnKey !== conversationKey) return;
    status.textContent = "";
    result.replaceChildren();
    result.dataset.state = "error";
    node("h2", [403, 413, 422].includes(error.status) ? "Question not accepted" : "Answer unavailable", result);
    node("p", error.message, result).setAttribute("role", "alert");
    result.focus();
  } finally {
    const refresh = externalDisclosure ? new AbortController() : undefined;
    queryUsageRefresh = refresh;
    setBusy(false);
    if (refresh) {
      await refreshUsage(refresh.signal);
      if (queryUsageRefresh === refresh) {
        queryUsageRefresh = undefined;
        updateAsk();
      }
    }
  }
});

idleAnswer();
initialize();
