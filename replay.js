"use strict";

// Replay only checked-in outputs. This file contains no retrieval or generation logic.
const fixture = fetch("replay-v1.json", { credentials: "omit" }).then(response => {
  if (!response.ok) throw new Error("The replay could not be loaded.");
  return response.json();
});
let activeRole;
window.ekaPreview = async (path, options = {}) => {
  const data = await fixture;
  activeRole ??= data.default_role;
  if (path.startsWith("/demo/session")) {
    const role = new URL(path, window.location.origin).searchParams.get("role");
    if (options.method === "POST" && data.roles.some(item => item.id === role)) activeRole = role;
    return { role: activeRole, roles: data.roles };
  }
  if (path === "/demo/samples") return data.samples;
  const results = data.results[activeRole];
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
