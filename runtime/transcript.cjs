// Host only. Read the private, single-session OpenClaw database without
// exporting prompts, reasoning, file paths, generic tool output or diagnostics.
"use strict";
const { DatabaseSync } = require("node:sqlite");
const { zstdDecompressSync } = require("node:zlib");
const { readFileSync } = require("node:fs");

const db = new DatabaseSync("state/agents/main/agent/openclaw-agent.sqlite", { readOnly: true });
const skill = readFileSync("workspace/skills/quantum-job-guardian/SKILL.md", "utf8");
const rows = db.prepare(
  "SELECT session_id,seq,created_at,message_role,event_json,event_zstd" +
  " FROM transcript_events WHERE message_role IS NOT NULL ORDER BY seq"
).all();
db.close();
const result = [];
for (const row of rows) {
  const serialized = row.event_json || zstdDecompressSync(row.event_zstd).toString("utf8");
  const m = JSON.parse(serialized).message;
  if (!m || m.role !== row.message_role) throw Error("Inconsistent role");
  const parts = typeof m.content === "string" ? [{ type: "text", text: m.content }] : m.content;
  const entry = { at: row.created_at, session: row.session_id, role: m.role, seq: row.seq };
  if (m.role === "user" || m.role === "assistant") {
    const calls = parts.filter(x => x.type === "toolCall");
    if (calls.length > 1) throw Error("Only one operation per decision");
    if (m.role === "assistant") {
      entry.provider = m.provider;
      entry.model = m.model;
    }
    if (calls.length) {
      const { name, arguments: args, id } = calls[0];
      entry.tool = name;
      entry.id = id;
      if (name === "exec") {
        if (Object.keys(args).some(k => !["title", "command", "timeout", "yieldMs", "workdir", "awaitResults"].includes(k))
            || ("awaitResults" in args && args.awaitResults !== true)
            || ("workdir" in args && args.workdir !== "/sandbox")) {
          throw Error("Unexpected exec options");
        }
        entry.command = args.command;
      } else if (name === "skills_read" && Object.keys(args).length === 1) {
        entry.skill = args.name;
      } else throw Error("Unexpected tool");
    } else {
      entry.text = parts.filter(x => x.type === "text").map(x => x.text).join("");
    }
  } else if (m.role === "toolResult") {
    const d = m.details;
    entry.id = m.toolCallId;
    entry.tool = m.toolName;
    entry.ok = m.isError === false;
    if (m.toolName === "skills_read") {
      entry.loaded = d.name === "quantum-job-guardian" && d.content === skill;
    } else if (m.toolName === "exec") {
      entry.ok = entry.ok && d.exitCode === 0 && d.status === "completed";
      entry.output = d.aggregated;
    } else throw Error("Unexpected tool result");
  } else throw Error("Unexpected role");
  result.push(entry);
}
process.stdout.write(JSON.stringify(result));
