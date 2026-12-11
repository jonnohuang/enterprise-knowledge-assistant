"use strict";

// Replay only the checked-in outputs.
const fixture = window.ekaRecordedFixture ? Promise.resolve(window.ekaRecordedFixture)
  : fetch("replay.json", { credentials: "omit" }).then(response => {
  if (!response.ok) throw new Error("The replay could not be loaded.");
  return response.json();
});
let legacyRole;
let lastResult;

window.ekaPreview = async (path, options = {}) => {
  const data = await fixture;
  if (path === "/demo/profile") {
    return data.execution ?? {
      mode: "offline", generation: null, embedding: "eka-hashed-tokens", dimensions: 64, store: "SQLite"
    };
  }
  if ([2, 3].includes(data.version)) {
    if (path === "/demo/session") return { role: "recorded", roles: [{ id: "recorded", label: "Recorded" }] };
    if (path === "/demo/samples") return { mode: "replay", scenarios: data.scenarios };
    if (path === "/demo/query") {
      const { question } = JSON.parse(options.body);
      if (!Object.hasOwn(data.results, question)) {
        throw new Error("Choose an included question for this replay.");
      }
      lastResult = data.results[question];
      return lastResult;
    }
    const id = path.split("/").at(-1);
    const evidence = lastResult?.evidence.find(item => item.evidence_id === id);
    if (!evidence) throw new Error("Evidence is unavailable for this recorded answer.");
    return evidence;
  }

  legacyRole ??= data.default_role;
  if (path.startsWith("/demo/session")) {
    const role = new URL(path, window.location.origin).searchParams.get("role");
    if (options.method === "POST" && data.roles.some(item => item.id === role)) legacyRole = role;
    return { role: legacyRole, roles: data.roles };
  }
  if (path === "/demo/samples") return data.samples;
  const results = data.results[legacyRole];
  if (path === "/demo/query") {
    const body = JSON.parse(options.body);
    const index = data.samples.findIndex(sample =>
      sample.question === body.question && sample.firmware === body.firmware);
    if (index < 0) throw new Error("Choose an included sample question for this replay.");
    return results[index];
  }
  const id = path.split("/").at(-1);
  const evidence = results.flatMap(result => result.evidence).find(item => item.evidence_id === id);
  if (!evidence) throw new Error("Evidence is unavailable in this replay role.");
  return evidence;
};
