// src/plugin.jsx
import {
  Badge as Badge6,
  EmptyState as EmptyState4,
  ErrorState as ErrorState4,
  host,
  ROUTES_AREA,
  Select as Select5,
  SelectContent as SelectContent5,
  SelectItem as SelectItem5,
  SelectTrigger as SelectTrigger5,
  SelectValue as SelectValue5,
  SIDEBAR_NAV_AREA,
  Tabs,
  TabsList,
  TabsTrigger,
  useQuery as useQuery5,
  useValue
} from "@hermes/plugin-sdk";
import { useEffect as useEffect6, useState as useState8 } from "react";

// src/logic.js
var LANES = [
  { id: "draft", label: "Draft" },
  { id: "running", label: "Running" },
  { id: "waiting_cto", label: "Waiting for you" },
  { id: "review", label: "Review" },
  { id: "blocked", label: "Blocked" },
  { id: "done", label: "Done" }
];
var NOTIFY_STATUSES = ["review", "blocked", "waiting_cto", "done"];
var HARNESSES = ["codex", "devin", "hermes", "command"];
var EFFORTS = ["low", "medium", "high", "xhigh"];
var ACCESS_LEVELS = ["read-only", "test-only", "write"];
var NOTIFY_EVENTS = ["review", "done", "blocked", "question", "resumed"];
function limitToForm(v) {
  if (v === null || v === void 0) return { mode: "unlimited", n: "2" };
  return { mode: "limit", n: String(v) };
}
function formToLimit(form) {
  if (form && form.mode === "unlimited") return { ok: true, value: null };
  const s = String((form && form.n) ?? "").trim();
  if (!/^\d+$/.test(s) || Number(s) > 100) return { ok: false, error: "Enter a whole number from 0 to 100" };
  return { ok: true, value: Number(s) };
}
var ROLE_NAME_RE = /^[a-z0-9][a-z0-9-]{1,40}$/;
var ENV_KEY_RE = /^[A-Z][A-Z0-9_]*$/;
var NEEDS_MODEL = ["codex", "devin", "hermes"];
var ROLE_PROFILE_TITLE = "This is an orch role profile";
var ROLE_PROFILE_MESSAGE = "Switch to your main profile to use Engineering.";
function isRoleProfile(name) {
  return typeof name === "string" && name.startsWith("orch-");
}
function shapeProject(p) {
  return { id: p.id, slug: p.slug, name: p.name, board: p.board_slug || null };
}
function listProjects(payload) {
  if (!payload || typeof payload !== "object") return [];
  const projects = Array.isArray(payload.projects) ? payload.projects : [];
  return projects.filter((p) => p && p.id && !p.archived).map(shapeProject);
}
function activeProject(payload) {
  const id = payload && typeof payload === "object" ? payload.active_id : null;
  return listProjects(payload).find((p) => p.id === id) || null;
}
function pickProject(payload, chosenId) {
  const all = listProjects(payload);
  return chosenId && all.find((p) => p.id === chosenId) || activeProject(payload);
}
function laneOf(task) {
  const status = task !== null && typeof task === "object" ? task.status : task;
  if (status === "cancelled") return null;
  if (status === "running" && task !== null && typeof task === "object") {
    if (task.run_count === 0 && task.active !== true) return "draft";
    return "running";
  }
  return LANES.some((l) => l.id === status) ? status : "blocked";
}
function statusLabel(status) {
  if (status === "cancelled") return "Cancelled";
  const lane2 = LANES.find((l) => l.id === status);
  return lane2 ? lane2.label : String(status || "unknown");
}
var byRecent = (a, b) => {
  const d = (b.updated_at || 0) - (a.updated_at || 0);
  return d !== 0 ? d : String(a.task_id).localeCompare(String(b.task_id));
};
function groupTasks(tasks) {
  const out = {};
  for (const l of LANES) out[l.id] = [];
  out.cancelled = [];
  for (const t of Array.isArray(tasks) ? tasks : []) {
    if (!t) continue;
    const lane2 = laneOf(t);
    if (lane2 === null) out.cancelled.push(t);
    else out[lane2].push(t);
  }
  for (const k of Object.keys(out)) out[k].sort(byRecent);
  return out;
}
var FAILISH = /* @__PURE__ */ new Set(["changes", "invalid", "timeout", "access_violation", "policy_violation", "error", "blocked"]);
function latestRun(runs, stage) {
  const list = Array.isArray(runs) ? runs : [];
  for (let n = list.length - 1; n >= 0; n--) {
    if (list[n] && list[n].stage_index === stage) return list[n];
  }
  return null;
}
function stageDots(task, runs) {
  const stages = Array.isArray(task?.stages) ? task.stages : [];
  const idx = Number.isInteger(task?.stage_index) ? task.stage_index : 0;
  const status = task?.status;
  if (status === "review" || status === "done") return stages.map(() => "pass");
  return stages.map((_, i) => {
    if (i < idx) {
      const last = latestRun(runs, i);
      return last && FAILISH.has(last.outcome) ? "fail" : "pass";
    }
    if (i === idx) {
      if (status === "running" || status === "waiting_cto") return "current";
      if (status === "blocked") return "fail";
    }
    return "pending";
  });
}
function statusEntries(prev) {
  if (prev instanceof Map) return prev;
  return new Map(Object.entries(prev || {}));
}
function snapshotStatuses(tasks) {
  const m = /* @__PURE__ */ new Map();
  for (const t of Array.isArray(tasks) ? tasks : []) if (t && t.task_id) m.set(t.task_id, t.status);
  return m;
}
function statusTransitions(prevMap, tasks) {
  if (prevMap === null || prevMap === void 0) return [];
  const prev = statusEntries(prevMap);
  const out = [];
  for (const t of Array.isArray(tasks) ? tasks : []) {
    if (!t || !t.task_id) continue;
    const from = prev.has(t.task_id) ? prev.get(t.task_id) : null;
    if (from !== t.status && NOTIFY_STATUSES.includes(t.status)) out.push({ task: t, from, to: t.status });
  }
  return out;
}
var NOTIFY_TITLES = {
  review: "Ready for your review",
  blocked: "Task blocked",
  waiting_cto: "Waiting for your answer",
  done: "Task done"
};
function notifyText(transition, projectName) {
  const task = transition.task;
  const title = NOTIFY_TITLES[transition.to] || "Task updated";
  const body = task.title || task.task_id;
  return { title: projectName ? `${title} \u2014 ${projectName}` : title, body };
}
function outcomeTone(outcome) {
  if (outcome === "pass") return "success";
  if (outcome === "question") return "warn";
  if (outcome === null || outcome === void 0 || outcome === "interrupted") return "muted";
  return "destructive";
}
function formatDuration(seconds) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "";
  const s = Math.round(seconds);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  return `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m`;
}
function runDuration(run) {
  if (!run) return "";
  if (typeof run.duration_s === "number") return formatDuration(run.duration_s);
  if (run.started_at && run.finished_at) return formatDuration(run.finished_at - run.started_at);
  return "";
}
function workerLabel(role) {
  if (!role) return "";
  const parts = [role.harness, role.model].filter(Boolean);
  return parts.join(" \xB7 ");
}
function parseApiError(err) {
  const raw = typeof err === "string" ? err : err && err.message ? String(err.message) : String(err ?? "");
  const m = /^\s*(\d{3})\b/.exec(raw);
  const status = m ? Number(m[1]) : null;
  let message = raw;
  let problems = [];
  const brace = raw.indexOf("{");
  if (brace !== -1) {
    try {
      const j = JSON.parse(raw.slice(brace));
      if (j && typeof j === "object") {
        const d = j.error ?? j.detail;
        if (typeof d === "string") message = d;
        else if (d !== void 0 && d !== null) message = JSON.stringify(d);
        if (Array.isArray(j.problems)) problems = j.problems.map(String);
      }
    } catch {
    }
  }
  const notInstalled = status === 503 || /orch not installed/.test(message);
  return { status, message, problems, notInstalled };
}
function emptyRoleForm() {
  return {
    name: "",
    description: "",
    harness: "codex",
    model: "",
    provider: "",
    effort: "",
    access: "read-only",
    soul: "",
    instructions: "",
    skills: [],
    env_keys: [],
    test_commands: [],
    command: [],
    max_attempts: "",
    timeout_s: ""
  };
}
var strList = (v) => Array.isArray(v) ? v.map(String) : [];
function roleToForm(role) {
  const r = role || {};
  return {
    ...emptyRoleForm(),
    name: r.name || "",
    description: r.description || "",
    harness: r.harness || "codex",
    model: r.model || "",
    provider: r.provider || "",
    effort: r.effort || "",
    access: r.access || "read-only",
    soul: r.soul || "",
    instructions: r.instructions || "",
    skills: strList(r.skills),
    env_keys: strList(r.env_keys),
    test_commands: strList(r.test_commands),
    command: strList(r.command),
    max_attempts: r.max_attempts === void 0 || r.max_attempts === null ? "" : String(r.max_attempts),
    timeout_s: r.timeout_s === void 0 || r.timeout_s === null ? "" : String(r.timeout_s)
  };
}
var nonBlank = (list) => strList(list).map((s) => s.trim()).filter(Boolean);
var blank = (v) => typeof v !== "string" || !v.trim();
function intField(v) {
  if (typeof v === "number") return v;
  const s = String(v ?? "").trim();
  return /^-?\d+$/.test(s) ? Number(s) : NaN;
}
function validateRoleForm(form) {
  const f = form || {};
  const problems = [];
  if (blank(f.name)) problems.push("name: required");
  else if (!ROLE_NAME_RE.test(f.name.trim())) problems.push("name: use 2-41 lowercase letters, digits or dashes, starting with a letter or digit");
  if (blank(f.description)) problems.push("description: required");
  else if (f.description.length > 200 || /[\r\n]/.test(f.description)) problems.push("description: one line, at most 200 characters");
  if (!HARNESSES.includes(f.harness)) problems.push(`harness: must be one of ${HARNESSES.join(", ")}`);
  if (NEEDS_MODEL.includes(f.harness) && blank(f.model)) problems.push(`model: required for the ${f.harness} harness`);
  if (!blank(f.provider) && f.harness !== "hermes") problems.push("provider: only for the hermes harness");
  if (f.effort && !EFFORTS.includes(f.effort)) problems.push(`effort: must be one of ${EFFORTS.join(", ")}`);
  if (!ACCESS_LEVELS.includes(f.access)) problems.push(`access: must be one of ${ACCESS_LEVELS.join(", ")}`);
  if (blank(f.soul)) problems.push("soul: required");
  if (blank(f.instructions)) problems.push("instructions: required");
  const tests = nonBlank(f.test_commands);
  if (f.access === "test-only" && tests.length === 0) problems.push("test commands: at least one is required for test-only access");
  if (f.access !== "test-only" && tests.length > 0) problems.push("test commands: only allowed for test-only access");
  if (f.harness === "command" && nonBlank(f.command).length === 0) problems.push("command: required for the command harness");
  for (const k of nonBlank(f.env_keys)) {
    if (!ENV_KEY_RE.test(k)) problems.push(`env key ${k}: use UPPER_SNAKE_CASE`);
  }
  if (!blank(String(f.max_attempts ?? ""))) {
    const n = intField(f.max_attempts);
    if (!(n >= 1 && n <= 10)) problems.push("max attempts: a whole number from 1 to 10");
  }
  if (!blank(String(f.timeout_s ?? ""))) {
    const n = intField(f.timeout_s);
    if (!(n >= 60 && n <= 14400)) problems.push("timeout: a whole number of seconds from 60 to 14400");
  }
  return problems;
}
function buildRolePayload(form) {
  const f = form || {};
  const out = {
    name: String(f.name || "").trim(),
    description: String(f.description || "").trim(),
    harness: f.harness,
    access: f.access,
    soul: f.soul,
    instructions: f.instructions
  };
  if (!blank(f.model)) out.model = f.model.trim();
  if (!blank(f.provider) && f.harness === "hermes") out.provider = f.provider.trim();
  if (f.effort) out.effort = f.effort;
  const skills = nonBlank(f.skills);
  if (skills.length && f.harness === "hermes") out.skills = skills;
  const env = nonBlank(f.env_keys);
  if (env.length) out.env_keys = env;
  const tests = nonBlank(f.test_commands);
  if (f.access === "test-only" && tests.length) out.test_commands = tests;
  const cmd = nonBlank(f.command);
  if (f.harness === "command" && cmd.length) out.command = cmd;
  if (!blank(String(f.max_attempts ?? ""))) out.max_attempts = intField(f.max_attempts);
  if (!blank(String(f.timeout_s ?? ""))) out.timeout_s = intField(f.timeout_s);
  return out;
}
function emptyBriefCard() {
  return { mode: "text", text: "", file: "", test_commands: [] };
}
function briefsToForm(stages, stored) {
  const out = {};
  for (const role of strList(stages)) {
    const b = stored && typeof stored === "object" && stored[role] || null;
    if (!b) {
      out[role] = emptyBriefCard();
      continue;
    }
    const isFile = b.source === "file" && typeof b.file === "string" && b.file;
    out[role] = {
      mode: isFile ? "file" : "text",
      text: !isFile && typeof b.text === "string" ? b.text : "",
      file: isFile ? b.file + (b.anchor ? `#${b.anchor}` : "") : "",
      test_commands: strList(b.test_commands)
    };
  }
  return out;
}
function briefsFormToPayload(stages, form) {
  const out = {};
  for (const role of strList(stages)) {
    const c = form && form[role] || null;
    if (!c) continue;
    const item = {};
    if (c.mode === "file") {
      if (!blank(c.file)) item.file = c.file.trim();
    } else if (!blank(c.text)) {
      item.text = c.text.trim();
    }
    const tests = nonBlank(c.test_commands);
    if (tests.length) item.test_commands = tests;
    if (Object.keys(item).length) out[role] = item;
  }
  return out;
}
function pipelineStagesValid(stages, roles) {
  const list = Array.isArray(stages) ? stages : [];
  const problems = [];
  if (list.length === 0) return ["add at least one stage"];
  const byName = new Map((Array.isArray(roles) ? roles : []).filter((r) => r && r.name).map((r) => [r.name, r]));
  const seen2 = /* @__PURE__ */ new Set();
  list.forEach((name, i) => {
    if (!name) {
      problems.push(`stage ${i + 1}: choose a role`);
      return;
    }
    if (seen2.has(name)) {
      problems.push(`stage ${i + 1}: ${name} is used twice`);
      return;
    }
    seen2.add(name);
    const role = byName.get(name);
    if (!role) {
      problems.push(`stage ${i + 1}: unknown role ${name}`);
      return;
    }
    if (i === 0 && role.access !== "write") problems.push(`stage 1: ${name} must be a write role (it has ${role.access})`);
    else if (i > 0 && role.access === "write") problems.push(`stage ${i + 1}: ${name} must not be a write role`);
  });
  return problems;
}
function policyToForm(p) {
  const x = p || {};
  return {
    forbid_paths: strList(x.forbid_paths),
    forbid_manifest_version_change: x.forbid_manifest_version_change === true,
    protected_branches: strList(x.protected_branches),
    max_changed_files: x.max_changed_files === null || x.max_changed_files === void 0 ? "" : String(x.max_changed_files)
  };
}
function policyProblems(form) {
  const v = String(form?.max_changed_files ?? "").trim();
  if (v === "") return [];
  const n = intField(v);
  return n >= 1 ? [] : ["max changed files: a whole number of at least 1, or empty for no limit"];
}
function formToPolicy(form) {
  const out = {
    forbid_paths: nonBlank(form.forbid_paths),
    forbid_manifest_version_change: form.forbid_manifest_version_change === true,
    protected_branches: nonBlank(form.protected_branches)
  };
  const v = String(form.max_changed_files ?? "").trim();
  if (v !== "") out.max_changed_files = intField(v);
  return out;
}

// src/api.js
var ctx = null;
var getProfile = () => "";
function bind(pluginCtx, profileGetter) {
  ctx = pluginCtx;
  getProfile = profileGetter || (() => "");
}
function osNotify(input) {
  try {
    ctx?.os?.notify?.(input);
  } catch {
  }
}
var q = (params) => {
  const parts = [];
  for (const [k, v] of Object.entries(params || {})) {
    if (v !== void 0 && v !== null && v !== "") parts.push(`${encodeURIComponent(k)}=${encodeURIComponent(v)}`);
  }
  const profile = getProfile();
  if (profile) parts.push(`profile=${encodeURIComponent(profile)}`);
  return parts.length ? `?${parts.join("&")}` : "";
};
function call(method, path, params, body) {
  if (!ctx) return Promise.reject(new Error("orch plugin is not registered"));
  const opts = { method };
  if (body !== void 0) opts.body = body;
  return ctx.rest(`${path}${q(params)}`, opts);
}
var get = (path, params) => call("GET", path, params);
var post = (path, body, params) => call("POST", path, params, body ?? {});
var seg = encodeURIComponent;
function describeError(err) {
  const e = parseApiError(err);
  return e.problems.length ? `${e.message}
- ${e.problems.join("\n- ")}` : e.message;
}
var getOverview = (project) => get("/overview", { project });
var getTask = (id) => get(`/tasks/${seg(id)}`);
var getRoles = () => get("/roles");
var getDrafts = () => get("/roles/drafts");
var getPresets = () => get("/roles/presets");
var getRoleDiff = (name) => get(`/roles/${seg(name)}/diff`);
var getPolicy = (project) => get("/policy", { project });
var getNotify = () => get("/notify");
var createTask = (body) => post("/tasks", body);
var updateDraft = (id, changes) => post(`/tasks/${seg(id)}/edit`, { changes });
var startTask = (id) => post(`/tasks/${seg(id)}/start`);
var answerTask = (id, text) => post(`/tasks/${seg(id)}/answer`, { text });
var acceptTask = (id, note) => post(`/tasks/${seg(id)}/accept`, { note: note || "" });
var rejectTask = (id, findings) => post(`/tasks/${seg(id)}/reject`, { findings });
var cancelTask = (id, reason) => post(`/tasks/${seg(id)}/cancel`, { reason });
var resumeTask = (id, confirm) => post(`/tasks/${seg(id)}/resume`, { confirm });
var saveRoleDraft = (role) => post("/roles/drafts", { role });
var approveRole = (name, confirm) => post(`/roles/${seg(name)}/approve`, { confirm });
var retireRole = (name, confirm) => post(`/roles/${seg(name)}/retire`, { confirm });
var draftWorker = (name, spec) => post(`/roles/${seg(name)}/worker`, spec);
var ensureBoard = (slug) => post(`/projects/${seg(slug)}/board`);
var savePipeline = (project, name, stages, description) => post("/pipelines", { project, name, stages, description: description || "" });
var savePolicy = (project, policy) => post("/policy", { project, policy });
var saveNotify = (config) => post("/notify", { config });
var getSettings = () => get("/settings");
var saveSettings = (settings) => post("/settings", { settings });

// src/views/BoardView.jsx
import {
  Badge,
  Button as Button2,
  Codicon as Codicon2,
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  EmptyState,
  Input as Input2,
  RowButton,
  ScrollArea,
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
  Textarea
} from "@hermes/plugin-sdk";
import { useEffect, useState as useState2 } from "react";

// src/views/common.jsx
import { Button, Codicon, Input, relativeTime, useQueryClient } from "@hermes/plugin-sdk";
import { useCallback, useState } from "react";
import { Fragment, jsx, jsxs } from "react/jsx-runtime";
var QK = "orch";
var S = {
  col: { display: "flex", flexDirection: "column", gap: 12 },
  colTight: { display: "flex", flexDirection: "column", gap: 6 },
  row: { display: "flex", alignItems: "center", gap: 8 },
  rowWrap: { display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" },
  between: { display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 },
  page: { padding: 16, display: "flex", flexDirection: "column", gap: 16 },
  section: { fontSize: "0.7rem", fontWeight: 600, textTransform: "uppercase", color: "var(--ui-text-tertiary)" },
  muted: { fontSize: "0.7rem", color: "var(--ui-text-tertiary)" },
  faint: { fontSize: "0.7rem", color: "var(--ui-text-quaternary)" },
  label: { fontSize: "0.7rem", fontWeight: 500, color: "var(--ui-text-secondary)" },
  text: { fontSize: "0.8rem", lineHeight: 1.4, overflowWrap: "anywhere" },
  mono: { fontFamily: "var(--font-mono, monospace)", fontSize: "0.7rem" },
  card: { border: "1px solid var(--ui-stroke-secondary)", borderRadius: 8, padding: "8px 10px", display: "flex", flexDirection: "column", gap: 6 },
  rowBtn: { display: "block", width: "100%", textAlign: "left", color: "inherit" },
  error: { border: "1px solid var(--ui-red)", borderRadius: 6, padding: "6px 8px", fontSize: "0.75rem", color: "var(--ui-red)", whiteSpace: "pre-wrap", overflowWrap: "anywhere" },
  warn: { border: "1px solid var(--ui-yellow)", borderRadius: 6, padding: "6px 8px", fontSize: "0.75rem", color: "var(--ui-yellow)", whiteSpace: "pre-wrap", overflowWrap: "anywhere" }
};
var ago = (seconds) => seconds ? relativeTime(seconds * 1e3) : "";
var errorText = (err) => describeError(err);
function Field({ label, hint, children }) {
  return /* @__PURE__ */ jsxs("div", { style: S.colTight, children: [
    label ? /* @__PURE__ */ jsx("div", { style: S.label, children: label }) : null,
    children,
    hint ? /* @__PURE__ */ jsx("div", { style: S.faint, children: hint }) : null
  ] });
}
function Problems({ message, problems, tone = "error" }) {
  const list = Array.isArray(problems) ? problems.filter(Boolean) : [];
  if (!message && list.length === 0) return null;
  return /* @__PURE__ */ jsxs("div", { role: tone === "error" ? "alert" : "status", style: tone === "error" ? S.error : S.warn, children: [
    list.length === 0 ? message : null,
    list.length > 0 ? /* @__PURE__ */ jsxs(Fragment, { children: [
      message && tone === "warn" ? /* @__PURE__ */ jsx("div", { children: message }) : null,
      list.map((p, i) => /* @__PURE__ */ jsxs("div", { children: [
        "\u2022 ",
        p
      ] }, i))
    ] }) : null
  ] });
}
function Spinner({ label }) {
  return /* @__PURE__ */ jsxs("span", { style: { ...S.row, gap: 6, color: "var(--ui-text-secondary)", fontSize: "0.8rem" }, children: [
    /* @__PURE__ */ jsx(Codicon, { name: "loading", spinning: true }),
    label
  ] });
}
function useAction() {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [problems, setProblems] = useState([]);
  const run = useCallback(
    async (fn) => {
      setBusy(true);
      setError("");
      setProblems([]);
      try {
        const value = await fn();
        return { ok: true, value };
      } catch (e) {
        const p = parseApiError(e);
        setError(p.message);
        setProblems(p.problems);
        return { ok: false, error: e };
      } finally {
        setBusy(false);
        qc.invalidateQueries({ queryKey: [QK] });
      }
    },
    [qc]
  );
  const clear = useCallback(() => {
    setError("");
    setProblems([]);
  }, []);
  return { run, busy, error, problems, clear };
}
function ListEditor({ items, onChange, placeholder, addLabel = "Add", disabled, mono }) {
  const list = Array.isArray(items) ? items : [];
  const set = (i, v) => onChange(list.map((x, n) => n === i ? v : x));
  return /* @__PURE__ */ jsxs("div", { style: S.colTight, children: [
    list.map((item, i) => /* @__PURE__ */ jsxs("div", { style: S.row, children: [
      /* @__PURE__ */ jsx(
        Input,
        {
          disabled,
          onChange: (e) => set(i, e.target.value),
          placeholder,
          style: { flex: 1, ...mono ? S.mono : {} },
          value: item
        }
      ),
      /* @__PURE__ */ jsx(
        Button,
        {
          "aria-label": "Remove",
          disabled,
          onClick: () => onChange(list.filter((_, n) => n !== i)),
          size: "icon-xs",
          variant: "ghost",
          children: /* @__PURE__ */ jsx(Codicon, { name: "close" })
        }
      )
    ] }, i)),
    /* @__PURE__ */ jsx("div", { children: /* @__PURE__ */ jsxs(Button, { disabled, onClick: () => onChange([...list, ""]), size: "xs", variant: "outline", children: [
      /* @__PURE__ */ jsx(Codicon, { name: "add" }),
      addLabel
    ] }) })
  ] });
}
function DiffText({ text }) {
  const lines = String(text || "").split("\n");
  return /* @__PURE__ */ jsx(Fragment, { children: lines.map((line, i) => {
    let color;
    if (line.startsWith("+") && !line.startsWith("+++")) color = "var(--ui-diff-add-foreground)";
    else if (line.startsWith("-") && !line.startsWith("---")) color = "var(--ui-diff-remove-foreground)";
    return /* @__PURE__ */ jsx("div", { style: color ? { color } : void 0, children: line || " " }, i);
  }) });
}
function mustMatch(typed, expected) {
  if (typed.trim() !== expected) throw new Error(`Type ${expected} exactly to confirm.`);
}

// src/views/BoardView.jsx
import { Fragment as Fragment2, jsx as jsx2, jsxs as jsxs2 } from "react/jsx-runtime";
var LANE_TONE = { draft: "outline", running: "default", waiting_cto: "warn", review: "warn", blocked: "destructive", done: "success" };
var DONE_VISIBLE = 5;
var lane = { minWidth: 0, display: "flex", flexDirection: "column", gap: 8 };
var linkButton = {
  background: "none",
  border: "none",
  padding: 0,
  cursor: "pointer",
  color: "var(--ui-accent)",
  font: "inherit",
  fontSize: "0.7rem"
};
function TaskCard({ task, selected, onSelect }) {
  const total = task.stages?.length || 0;
  const chip = task.stage_role ? `${task.stage_role} ${(task.stage_index || 0) + 1}/${total}` : null;
  const style = {
    ...S.card,
    ...S.rowBtn,
    cursor: "pointer",
    ...selected ? { borderColor: "var(--ui-accent)" } : {}
  };
  return /* @__PURE__ */ jsxs2(RowButton, { onClick: () => onSelect(task.task_id), style, children: [
    /* @__PURE__ */ jsx2("div", { style: { ...S.text, fontWeight: 500, minWidth: 0, overflowWrap: "anywhere" }, children: task.title || "(untitled)" }),
    /* @__PURE__ */ jsxs2("div", { style: { ...S.rowWrap, marginTop: 4 }, children: [
      chip ? /* @__PURE__ */ jsx2(Badge, { variant: "outline", children: chip }) : null,
      task.rework_count > 0 ? /* @__PURE__ */ jsxs2(Badge, { variant: "warn", children: [
        "rework \xD7",
        task.rework_count
      ] }) : null,
      task.pending_question ? /* @__PURE__ */ jsx2(Badge, { variant: "warn", children: "question" }) : null
    ] }),
    /* @__PURE__ */ jsxs2("div", { style: { ...S.between, marginTop: 4 }, children: [
      /* @__PURE__ */ jsx2("span", { style: S.muted, children: task.task_id }),
      /* @__PURE__ */ jsx2("span", { style: S.muted, children: ago(task.updated_at) })
    ] })
  ] });
}
function Lanes({ groups, selectedId, onSelect }) {
  const [showAllDone, setShowAllDone] = useState2(false);
  return /* @__PURE__ */ jsx2(ScrollArea, { style: { flex: 1, minHeight: 0 }, children: /* @__PURE__ */ jsx2("div", { style: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(8.5rem, 1fr))", gap: 10, padding: 12, alignItems: "start" }, children: LANES.map((l) => {
    const all = groups[l.id];
    const hidden = l.id === "done" && !showAllDone ? Math.max(0, all.length - DONE_VISIBLE) : 0;
    const shown = hidden ? all.slice(0, DONE_VISIBLE) : all;
    return /* @__PURE__ */ jsxs2("div", { style: lane, children: [
      /* @__PURE__ */ jsxs2("div", { style: { ...S.row, ...S.section }, children: [
        /* @__PURE__ */ jsx2("span", { children: l.label }),
        /* @__PURE__ */ jsx2(Badge, { variant: all.length ? LANE_TONE[l.id] : "muted", children: all.length })
      ] }),
      all.length === 0 ? /* @__PURE__ */ jsx2("div", { style: S.faint, children: "\u2014" }) : shown.map((t) => /* @__PURE__ */ jsx2(TaskCard, { onSelect, selected: t.task_id === selectedId, task: t }, t.task_id)),
      l.id === "done" && all.length > DONE_VISIBLE ? /* @__PURE__ */ jsx2("button", { onClick: () => setShowAllDone((v) => !v), style: { ...linkButton, alignSelf: "flex-start" }, type: "button", children: showAllDone ? "Show fewer" : `Show all (${all.length})` }) : null
    ] }, l.id);
  }) }) });
}
function CancelledList({ tasks, selectedId, onSelect }) {
  return /* @__PURE__ */ jsxs2("div", { style: { ...S.colTight, padding: "8px 16px", borderTop: "1px solid var(--ui-stroke-secondary)", maxHeight: "30%", overflowY: "auto" }, children: [
    /* @__PURE__ */ jsx2("div", { style: S.section, children: "Cancelled" }),
    tasks.map((t) => /* @__PURE__ */ jsxs2(
      RowButton,
      {
        onClick: () => onSelect(t.task_id),
        style: { ...S.rowBtn, ...S.between, cursor: "pointer", ...t.task_id === selectedId ? { color: "var(--ui-accent)" } : {} },
        children: [
          /* @__PURE__ */ jsx2("span", { style: { ...S.text, minWidth: 0 }, children: t.title || "(untitled)" }),
          /* @__PURE__ */ jsx2("span", { style: S.muted, children: t.task_id })
        ]
      },
      t.task_id
    ))
  ] });
}
var BRIEF_PLACEHOLDER = { dev: "What to implement", audit: "What to check", qa: "How and what to test" };
function BriefCard({ role, access, card, onChange, disabled }) {
  const c = card || emptyBriefCard();
  const set = (patch) => onChange({ ...c, ...patch });
  return /* @__PURE__ */ jsx2("div", { style: S.card, children: /* @__PURE__ */ jsxs2("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsxs2("div", { style: S.row, children: [
      /* @__PURE__ */ jsx2("span", { style: { ...S.text, fontWeight: 500 }, children: role }),
      access ? /* @__PURE__ */ jsx2(Badge, { variant: "outline", children: access }) : null,
      /* @__PURE__ */ jsx2("div", { style: { flex: 1 } }),
      /* @__PURE__ */ jsxs2(Select, { disabled, onValueChange: (mode) => set({ mode }), value: c.mode, children: [
        /* @__PURE__ */ jsx2(SelectTrigger, { style: { width: "9rem" }, children: /* @__PURE__ */ jsx2(SelectValue, {}) }),
        /* @__PURE__ */ jsxs2(SelectContent, { children: [
          /* @__PURE__ */ jsx2(SelectItem, { value: "text", children: "Text" }),
          /* @__PURE__ */ jsx2(SelectItem, { value: "file", children: "File in repo" })
        ] })
      ] })
    ] }),
    c.mode === "file" ? /* @__PURE__ */ jsx2(Input2, { disabled, onChange: (e) => set({ file: e.target.value }), placeholder: "docs/plans/x.md#section", style: S.mono, value: c.file }) : /* @__PURE__ */ jsx2(Textarea, { disabled, onChange: (e) => set({ text: e.target.value }), placeholder: BRIEF_PLACEHOLDER[role] || "What this stage must do", rows: 3, value: c.text }),
    access === "test-only" ? /* @__PURE__ */ jsx2(Field, { hint: "`{base}` and `{head}` are replaced with the task's commits", label: "Test commands", children: /* @__PURE__ */ jsx2(ListEditor, { addLabel: "Add command", disabled, items: c.test_commands, mono: true, onChange: (test_commands) => set({ test_commands }), placeholder: "bash scripts/qa.sh {base} {head}" }) }) : null
  ] }) });
}
function TaskFields({ value, onChange, pipelines, roles = [], disabled }) {
  const usable = pipelines.filter((p) => !p.error);
  const chosen = usable.some((p) => p.name === value.pipeline) ? value.pipeline : usable[0]?.name || "";
  const stages = usable.find((p) => p.name === chosen)?.stages || [];
  const set = (patch) => onChange({ ...value, ...patch });
  return /* @__PURE__ */ jsxs2(Fragment2, { children: [
    /* @__PURE__ */ jsx2(Field, { label: "Title", children: /* @__PURE__ */ jsx2(Input2, { disabled, onChange: (e) => set({ title: e.target.value }), value: value.title }) }),
    /* @__PURE__ */ jsx2(Field, { label: "Description", children: /* @__PURE__ */ jsx2(Textarea, { disabled, onChange: (e) => set({ body: e.target.value }), rows: 5, value: value.body }) }),
    /* @__PURE__ */ jsx2(Field, { label: "Acceptance criteria", children: /* @__PURE__ */ jsx2(ListEditor, { addLabel: "Add criterion", disabled, items: value.acceptance, onChange: (acceptance) => set({ acceptance }), placeholder: "What must be true when this is done?" }) }),
    /* @__PURE__ */ jsx2(Field, { label: "Pipeline", children: /* @__PURE__ */ jsxs2(Select, { disabled: disabled || usable.length === 0, onValueChange: (pipeline) => set({ pipeline }), value: chosen, children: [
      /* @__PURE__ */ jsx2(SelectTrigger, { children: /* @__PURE__ */ jsx2(SelectValue, { placeholder: "Choose a pipeline" }) }),
      /* @__PURE__ */ jsx2(SelectContent, { children: usable.map((p) => /* @__PURE__ */ jsxs2(SelectItem, { value: p.name, children: [
        p.name,
        " \u2014 ",
        (p.stages || []).join(" \u2192 ")
      ] }, p.name)) })
    ] }) }),
    stages.length ? /* @__PURE__ */ jsx2(Field, { hint: "Empty = the role works from its expert instructions only.", label: "Stage briefs", children: /* @__PURE__ */ jsx2("div", { style: S.col, children: stages.map((role) => /* @__PURE__ */ jsx2(
      BriefCard,
      {
        access: roles.find((r) => r.name === role)?.access,
        card: value.briefs?.[role],
        disabled,
        onChange: (card) => set({ briefs: { ...value.briefs || {}, [role]: card } }),
        role
      },
      role
    )) }) }) : null
  ] });
}
function NewTaskDialog({ open, onClose, project, pipelines, roles, onCreated }) {
  const usable = pipelines.filter((p) => !p.error);
  const [form, setForm] = useState2({ title: "", body: "", acceptance: [], pipeline: "", briefs: {} });
  const act = useAction();
  useEffect(() => {
    if (open) {
      setForm({ title: "", body: "", acceptance: [], pipeline: usable[0]?.name || "", briefs: {} });
      act.clear();
    }
  }, [open]);
  const chosen = usable.some((p) => p.name === form.pipeline) ? form.pipeline : usable[0]?.name || "";
  const canCreate = Boolean(form.title.trim() && chosen) && !act.busy;
  const create = async (start) => {
    const stages = usable.find((p) => p.name === chosen)?.stages || [];
    const briefs = briefsFormToPayload(stages, form.briefs);
    const res = await act.run(async () => {
      const created = await createTask({
        project: project.slug,
        title: form.title.trim(),
        body: form.body,
        acceptance: form.acceptance.map((a) => a.trim()).filter(Boolean),
        pipeline: chosen,
        start,
        ...Object.keys(briefs).length ? { briefs } : {}
      });
      onCreated(created.task_id);
      if (start) await startTask(created.task_id);
      return created;
    });
    if (res.ok) onClose();
  };
  return /* @__PURE__ */ jsx2(Dialog, { onOpenChange: (v) => !v && !act.busy && onClose(), open, children: /* @__PURE__ */ jsxs2(DialogContent, { className: "max-w-2xl", children: [
    /* @__PURE__ */ jsxs2(DialogHeader, { children: [
      /* @__PURE__ */ jsx2(DialogTitle, { children: "New task" }),
      /* @__PURE__ */ jsx2(DialogDescription, { children: "Save as draft to review it first, or start it now." })
    ] }),
    usable.length === 0 ? /* @__PURE__ */ jsx2(Problems, { message: "This project has no pipeline yet. Create one in the Pipelines tab first.", tone: "warn" }) : null,
    /* @__PURE__ */ jsx2(TaskFields, { disabled: act.busy, onChange: setForm, pipelines, roles, value: form }),
    /* @__PURE__ */ jsx2(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs2(DialogFooter, { children: [
      /* @__PURE__ */ jsx2(Button2, { disabled: act.busy, onClick: onClose, variant: "ghost", children: "Cancel" }),
      /* @__PURE__ */ jsx2(Button2, { disabled: !canCreate, onClick: () => create(false), variant: "outline", children: "Save as draft" }),
      /* @__PURE__ */ jsx2(Button2, { disabled: !canCreate, onClick: () => create(true), children: act.busy ? "Creating\u2026" : "Create and start" })
    ] })
  ] }) });
}
function BoardView({ project, overview, selectedId, onSelect }) {
  const [open, setOpen] = useState2(false);
  const [showCancelled, setShowCancelled] = useState2(false);
  const board = useAction();
  if (!project.board) {
    return /* @__PURE__ */ jsxs2("div", { style: { ...S.col, ...S.page, alignItems: "center" }, children: [
      /* @__PURE__ */ jsx2(EmptyState, { description: "Engineering tasks live on a Kanban board owned by this project.", title: `${project.name} has no board yet` }),
      /* @__PURE__ */ jsxs2(Button2, { disabled: board.busy, onClick: () => board.run(() => ensureBoard(project.slug)), children: [
        /* @__PURE__ */ jsx2(Codicon2, { name: "add" }),
        board.busy ? "Creating\u2026" : "Create board"
      ] }),
      /* @__PURE__ */ jsx2(Problems, { message: board.error, problems: board.problems })
    ] });
  }
  const tasks = overview?.tasks || [];
  const groups = groupTasks(tasks);
  const cancelled = groups.cancelled;
  const pipelines = overview?.pipelines || [];
  const hasPipeline = pipelines.some((p) => !p.error);
  return /* @__PURE__ */ jsxs2("div", { style: { display: "flex", flexDirection: "column", flex: 1, minHeight: 0 }, children: [
    /* @__PURE__ */ jsxs2("div", { style: { ...S.between, padding: "10px 16px 0" }, children: [
      /* @__PURE__ */ jsxs2("span", { style: S.muted, children: [
        "Board ",
        project.board,
        " \xB7 refreshes every 5 s",
        cancelled.length > 0 ? /* @__PURE__ */ jsxs2(Fragment2, { children: [
          " \xB7 ",
          /* @__PURE__ */ jsxs2("button", { onClick: () => setShowCancelled((v) => !v), style: linkButton, type: "button", children: [
            cancelled.length,
            " cancelled"
          ] })
        ] }) : null,
        !hasPipeline && overview ? " \xB7 no pipeline yet \u2014 create one in Pipelines to add tasks" : ""
      ] }),
      /* @__PURE__ */ jsxs2(Button2, { disabled: !hasPipeline, onClick: () => setOpen(true), size: "sm", children: [
        /* @__PURE__ */ jsx2(Codicon2, { name: "add" }),
        "New task"
      ] })
    ] }),
    tasks.length === 0 ? /* @__PURE__ */ jsx2(EmptyState, { description: "Create a task and the pipeline starts working on it.", title: "No tasks yet" }) : /* @__PURE__ */ jsx2(Lanes, { groups, onSelect, selectedId }),
    showCancelled && cancelled.length > 0 ? /* @__PURE__ */ jsx2(CancelledList, { onSelect, selectedId, tasks: cancelled }) : null,
    /* @__PURE__ */ jsx2(NewTaskDialog, { onClose: () => setOpen(false), onCreated: onSelect, open, pipelines, project, roles: overview?.roles || [] })
  ] });
}

// src/views/PipelinesView.jsx
import {
  Badge as Badge2,
  Button as Button3,
  Codicon as Codicon3,
  Dialog as Dialog2,
  DialogContent as DialogContent2,
  DialogDescription as DialogDescription2,
  DialogFooter as DialogFooter2,
  DialogHeader as DialogHeader2,
  DialogTitle as DialogTitle2,
  EmptyState as EmptyState2,
  Input as Input3,
  Select as Select2,
  SelectContent as SelectContent2,
  SelectItem as SelectItem2,
  SelectTrigger as SelectTrigger2,
  SelectValue as SelectValue2
} from "@hermes/plugin-sdk";
import { useState as useState3 } from "react";
import { jsx as jsx3, jsxs as jsxs3 } from "react/jsx-runtime";
function StageChips({ stages }) {
  return /* @__PURE__ */ jsx3("div", { style: S.rowWrap, children: (stages || []).map((s, i) => /* @__PURE__ */ jsxs3("span", { style: S.row, children: [
    i > 0 ? /* @__PURE__ */ jsx3(Codicon3, { name: "arrow-right", style: { color: "var(--ui-text-quaternary)" } }) : null,
    /* @__PURE__ */ jsx3(Badge2, { variant: "outline", children: s })
  ] }, `${s}-${i}`)) });
}
function PipelineDialog({ initial, project, roles, onClose }) {
  const isNew = !initial;
  const [name, setName] = useState3(initial?.name || "");
  const [description, setDescription] = useState3(initial?.description || "");
  const [stages, setStages] = useState3(initial?.stages?.length ? [...initial.stages] : [""]);
  const act = useAction();
  const active = roles.filter((r) => !r.error);
  const local = pipelineStagesValid(stages, active);
  const nameOk = /^[a-z0-9][a-z0-9-]{1,40}$/.test(name);
  const move = (i, d) => {
    const j = i + d;
    if (j < 0 || j >= stages.length) return;
    const next = [...stages];
    [next[i], next[j]] = [next[j], next[i]];
    setStages(next);
  };
  const save = async () => {
    const r = await act.run(() => savePipeline(project.slug, name, stages, description.trim()));
    if (r.ok) onClose();
  };
  return /* @__PURE__ */ jsx3(Dialog2, { onOpenChange: (v) => !v && !act.busy && onClose(), open: true, children: /* @__PURE__ */ jsxs3(DialogContent2, { className: "max-w-xl", children: [
    /* @__PURE__ */ jsxs3(DialogHeader2, { children: [
      /* @__PURE__ */ jsx3(DialogTitle2, { children: isNew ? "New pipeline" : `Edit ${initial.name}` }),
      /* @__PURE__ */ jsx3(DialogDescription2, { children: "Stages run in order. The first stage writes code; the rest review or test it." })
    ] }),
    /* @__PURE__ */ jsx3(Field, { hint: "Lowercase letters, digits and dashes.", label: "Name", children: /* @__PURE__ */ jsx3(Input3, { disabled: act.busy || !isNew, onChange: (e) => setName(e.target.value), value: name }) }),
    /* @__PURE__ */ jsx3(Field, { label: "Description", children: /* @__PURE__ */ jsx3(Input3, { disabled: act.busy, onChange: (e) => setDescription(e.target.value), value: description }) }),
    /* @__PURE__ */ jsx3(Field, { label: "Stages", children: /* @__PURE__ */ jsxs3("div", { style: S.colTight, children: [
      stages.map((stage, i) => /* @__PURE__ */ jsxs3("div", { style: S.row, children: [
        /* @__PURE__ */ jsx3("span", { style: { ...S.muted, width: "1.2rem" }, children: i + 1 }),
        /* @__PURE__ */ jsx3("div", { style: { flex: 1, minWidth: 0 }, children: /* @__PURE__ */ jsxs3(Select2, { disabled: act.busy, onValueChange: (v) => setStages(stages.map((x, n) => n === i ? v : x)), value: stage, children: [
          /* @__PURE__ */ jsx3(SelectTrigger2, { children: /* @__PURE__ */ jsx3(SelectValue2, { placeholder: "Choose a role" }) }),
          /* @__PURE__ */ jsx3(SelectContent2, { children: active.map((r) => /* @__PURE__ */ jsxs3(SelectItem2, { value: r.name, children: [
            r.name,
            " (",
            r.access,
            ")"
          ] }, r.name)) })
        ] }) }),
        /* @__PURE__ */ jsx3(Button3, { "aria-label": "Move up", disabled: act.busy || i === 0, onClick: () => move(i, -1), size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx3(Codicon3, { name: "arrow-up" }) }),
        /* @__PURE__ */ jsx3(Button3, { "aria-label": "Move down", disabled: act.busy || i === stages.length - 1, onClick: () => move(i, 1), size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx3(Codicon3, { name: "arrow-down" }) }),
        /* @__PURE__ */ jsx3(Button3, { "aria-label": "Remove stage", disabled: act.busy || stages.length === 1, onClick: () => setStages(stages.filter((_, n) => n !== i)), size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx3(Codicon3, { name: "close" }) })
      ] }, i)),
      /* @__PURE__ */ jsx3("div", { children: /* @__PURE__ */ jsxs3(Button3, { disabled: act.busy, onClick: () => setStages([...stages, ""]), size: "xs", variant: "outline", children: [
        /* @__PURE__ */ jsx3(Codicon3, { name: "add" }),
        "Add stage"
      ] }) })
    ] }) }),
    local.length ? /* @__PURE__ */ jsx3(Problems, { message: "Heads up:", problems: local, tone: "warn" }) : null,
    /* @__PURE__ */ jsx3(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs3(DialogFooter2, { children: [
      /* @__PURE__ */ jsx3(Button3, { disabled: act.busy, onClick: onClose, variant: "ghost", children: "Cancel" }),
      /* @__PURE__ */ jsx3(Button3, { disabled: act.busy || !nameOk || stages.some((s) => !s), onClick: save, children: act.busy ? "Saving\u2026" : "Save pipeline" })
    ] })
  ] }) });
}
function PipelinesView({ project, overview }) {
  const [editing, setEditing] = useState3(null);
  const pipelines = overview?.pipelines || [];
  const roles = overview?.roles || [];
  return /* @__PURE__ */ jsxs3("div", { style: S.page, children: [
    /* @__PURE__ */ jsxs3("div", { style: S.between, children: [
      /* @__PURE__ */ jsxs3("div", { style: S.muted, children: [
        "Pipelines of ",
        project.name,
        "."
      ] }),
      /* @__PURE__ */ jsxs3(Button3, { onClick: () => setEditing("new"), size: "sm", children: [
        /* @__PURE__ */ jsx3(Codicon3, { name: "add" }),
        "New pipeline"
      ] })
    ] }),
    pipelines.length === 0 ? /* @__PURE__ */ jsx3(EmptyState2, { description: "A pipeline is an ordered list of roles. Tasks need one to start.", title: "No pipelines yet" }) : null,
    pipelines.map((p) => /* @__PURE__ */ jsxs3("div", { style: S.card, children: [
      /* @__PURE__ */ jsxs3("div", { style: S.between, children: [
        /* @__PURE__ */ jsx3("span", { style: { ...S.text, fontWeight: 600 }, children: p.name }),
        p.error ? null : /* @__PURE__ */ jsx3(Button3, { onClick: () => setEditing(p), size: "xs", variant: "outline", children: "Edit" })
      ] }),
      p.error ? /* @__PURE__ */ jsx3(Problems, { message: p.error }) : /* @__PURE__ */ jsx3(StageChips, { stages: p.stages }),
      p.description ? /* @__PURE__ */ jsx3("div", { style: S.muted, children: p.description }) : null
    ] }, p.name)),
    editing ? /* @__PURE__ */ jsx3(PipelineDialog, { initial: editing === "new" ? null : editing, onClose: () => setEditing(null), project, roles }) : null
  ] });
}

// src/views/RulesView.jsx
import { Button as Button4, ErrorState, Input as Input4, Switch, useQuery } from "@hermes/plugin-sdk";
import { useEffect as useEffect2, useState as useState4 } from "react";
import { jsx as jsx4, jsxs as jsxs4 } from "react/jsx-runtime";
function RulesView({ project }) {
  const q2 = useQuery({ queryKey: [QK, "policy", project.slug], queryFn: () => getPolicy(project.slug) });
  const [form, setForm] = useState4(null);
  const [saved, setSaved] = useState4(false);
  const act = useAction();
  useEffect2(() => {
    setForm(null);
  }, [project.slug]);
  useEffect2(() => {
    if (q2.data && form === null) setForm(policyToForm(q2.data));
  }, [q2.data, form]);
  if (q2.isError) return /* @__PURE__ */ jsx4(ErrorState, { description: errorText(q2.error), title: "Could not load the rules" });
  if (!form) return /* @__PURE__ */ jsx4("div", { style: S.page, children: /* @__PURE__ */ jsx4("div", { style: S.faint, children: "Loading\u2026" }) });
  const set = (patch) => {
    setSaved(false);
    setForm((f) => ({ ...f, ...patch }));
  };
  const local = policyProblems(form);
  const save = async () => {
    const r = await act.run(() => savePolicy(project.slug, formToPolicy(form)));
    if (r.ok) {
      setForm(policyToForm(r.value));
      setSaved(true);
    }
  };
  return /* @__PURE__ */ jsxs4("div", { style: { ...S.page, maxWidth: "40rem" }, children: [
    /* @__PURE__ */ jsxs4("div", { style: S.muted, children: [
      "Standing rules for ",
      project.name,
      ". A task that breaks them cannot be accepted. Saved values are shown as the rules currently in force."
    ] }),
    /* @__PURE__ */ jsx4(Field, { hint: "Glob patterns, e.g. secrets/* or *.pem.", label: "Forbidden paths", children: /* @__PURE__ */ jsx4(ListEditor, { addLabel: "Add path", disabled: act.busy, items: form.forbid_paths, mono: true, onChange: (v) => set({ forbid_paths: v }), placeholder: "path/or/glob" }) }),
    /* @__PURE__ */ jsxs4("div", { style: S.between, children: [
      /* @__PURE__ */ jsxs4("div", { style: S.colTight, children: [
        /* @__PURE__ */ jsx4("div", { style: S.label, children: "Block manifest version change" }),
        /* @__PURE__ */ jsx4("div", { style: S.faint, children: "Refuse tasks that change the version in the project manifest." })
      ] }),
      /* @__PURE__ */ jsx4(Switch, { checked: form.forbid_manifest_version_change, disabled: act.busy, onCheckedChange: (v) => set({ forbid_manifest_version_change: v === true }) })
    ] }),
    /* @__PURE__ */ jsx4(Field, { hint: "Tasks may never be committed to these branches.", label: "Protected branches", children: /* @__PURE__ */ jsx4(ListEditor, { addLabel: "Add branch", disabled: act.busy, items: form.protected_branches, mono: true, onChange: (v) => set({ protected_branches: v }), placeholder: "main" }) }),
    /* @__PURE__ */ jsx4(Field, { hint: "Leave empty for no limit.", label: "Max changed files", children: /* @__PURE__ */ jsx4(Input4, { disabled: act.busy, inputMode: "numeric", onChange: (e) => set({ max_changed_files: e.target.value }), style: { maxWidth: "10rem" }, value: form.max_changed_files }) }),
    local.length ? /* @__PURE__ */ jsx4(Problems, { message: "", problems: local }) : null,
    /* @__PURE__ */ jsx4(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs4("div", { style: S.row, children: [
      /* @__PURE__ */ jsx4(Button4, { disabled: act.busy || local.length > 0, onClick: save, children: act.busy ? "Saving\u2026" : "Save rules" }),
      saved ? /* @__PURE__ */ jsx4("span", { style: { ...S.muted, color: "var(--ui-green)" }, children: "Saved." }) : null
    ] })
  ] });
}

// src/views/SettingsView.jsx
import { Badge as Badge4, Button as Button6, Checkbox, Input as Input6, Select as Select4, SelectContent as SelectContent4, SelectItem as SelectItem4, SelectTrigger as SelectTrigger4, SelectValue as SelectValue4, Switch as Switch2, useQuery as useQuery3 } from "@hermes/plugin-sdk";
import { useEffect as useEffect4, useState as useState6 } from "react";

// src/views/TeamView.jsx
import {
  Badge as Badge3,
  Button as Button5,
  Codicon as Codicon4,
  ConfirmDialog,
  Dialog as Dialog3,
  DialogContent as DialogContent3,
  DialogDescription as DialogDescription3,
  DialogFooter as DialogFooter3,
  DialogHeader as DialogHeader3,
  DialogTitle as DialogTitle3,
  EmptyState as EmptyState3,
  ErrorState as ErrorState2,
  Input as Input5,
  LogView,
  RowButton as RowButton2,
  Select as Select3,
  SelectContent as SelectContent3,
  SelectItem as SelectItem3,
  SelectTrigger as SelectTrigger3,
  SelectValue as SelectValue3,
  Textarea as Textarea2,
  useQuery as useQuery2,
  useQueryClient as useQueryClient2
} from "@hermes/plugin-sdk";
import { useEffect as useEffect3, useState as useState5 } from "react";
import { Fragment as Fragment3, jsx as jsx5, jsxs as jsxs5 } from "react/jsx-runtime";
var ACCESS_TONE = { write: "warn", "test-only": "default", "read-only": "muted" };
var DEFAULT = "__default__";
var POLL = 1e4;
function useRoles() {
  return useQuery2({ queryKey: [QK, "roles"], queryFn: getRoles, refetchInterval: POLL });
}
function useDrafts() {
  return useQuery2({ queryKey: [QK, "drafts"], queryFn: getDrafts, refetchInterval: POLL });
}
function TextBlock({ label, text }) {
  return /* @__PURE__ */ jsxs5("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx5("div", { style: S.label, children: label }),
    /* @__PURE__ */ jsx5(LogView, { className: "max-h-48", children: text || "\u2014" })
  ] });
}
function Fact({ label, value }) {
  return /* @__PURE__ */ jsxs5("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx5("div", { style: S.label, children: label }),
    /* @__PURE__ */ jsx5("div", { style: S.text, children: value === void 0 || value === null || value === "" ? "\u2014" : String(value) })
  ] });
}
function WorkerDialog({ role, onClose }) {
  const presets = useQuery2({ queryKey: [QK, "presets"], queryFn: getPresets, staleTime: 6e4 });
  const names = Object.keys(presets.data || {});
  const [choice, setChoice] = useState5("");
  const [harness, setHarness] = useState5("codex");
  const [model, setModel] = useState5("");
  const [provider, setProvider] = useState5("");
  const [effort, setEffort] = useState5(DEFAULT);
  const act = useAction();
  useEffect3(() => {
    if (role) {
      setChoice("");
      setHarness(role.harness === "command" ? "codex" : role.harness || "codex");
      setModel(role.model || "");
      setProvider(role.provider || "");
      setEffort(role.effort || DEFAULT);
      act.clear();
    }
  }, [role?.name]);
  if (!role) return null;
  const custom = choice === "custom";
  const ready = custom ? Boolean(model.trim()) : Boolean(choice);
  const save = async () => {
    const spec = custom ? {
      harness,
      model: model.trim(),
      ...harness === "hermes" && provider.trim() ? { provider: provider.trim() } : {},
      ...effort !== DEFAULT ? { effort } : {}
    } : { preset: choice };
    const r = await act.run(() => draftWorker(role.name, spec));
    if (r.ok) onClose(true);
  };
  return /* @__PURE__ */ jsx5(Dialog3, { onOpenChange: (v) => !v && !act.busy && onClose(false), open: true, children: /* @__PURE__ */ jsxs5(DialogContent3, { className: "max-w-lg", children: [
    /* @__PURE__ */ jsxs5(DialogHeader3, { children: [
      /* @__PURE__ */ jsxs5(DialogTitle3, { children: [
        "Change worker for ",
        role.name
      ] }),
      /* @__PURE__ */ jsxs5(DialogDescription3, { children: [
        "Currently ",
        workerLabel(role) || "unknown",
        ". This creates a draft that stays inactive until you approve it."
      ] })
    ] }),
    presets.isError ? /* @__PURE__ */ jsx5(Problems, { message: errorText(presets.error) }) : null,
    /* @__PURE__ */ jsx5(Field, { label: "Worker", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: setChoice, value: choice, children: [
      /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, { placeholder: "Choose a preset or custom" }) }),
      /* @__PURE__ */ jsxs5(SelectContent3, { children: [
        names.map((n) => /* @__PURE__ */ jsxs5(SelectItem3, { value: n, children: [
          n,
          " \u2014 ",
          workerLabel(presets.data[n])
        ] }, n)),
        /* @__PURE__ */ jsx5(SelectItem3, { value: "custom", children: "Custom\u2026" })
      ] })
    ] }) }),
    custom ? /* @__PURE__ */ jsxs5(Fragment3, { children: [
      /* @__PURE__ */ jsx5(Field, { label: "Harness", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: setHarness, value: harness, children: [
        /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, {}) }),
        /* @__PURE__ */ jsx5(SelectContent3, { children: ["codex", "devin", "hermes"].map((h) => /* @__PURE__ */ jsx5(SelectItem3, { value: h, children: h }, h)) })
      ] }) }),
      /* @__PURE__ */ jsx5(Field, { label: "Model", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, onChange: (e) => setModel(e.target.value), value: model }) }),
      harness === "hermes" ? /* @__PURE__ */ jsx5(Field, { label: "Provider (optional)", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, onChange: (e) => setProvider(e.target.value), value: provider }) }) : null,
      /* @__PURE__ */ jsx5(Field, { label: "Effort", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: setEffort, value: effort, children: [
        /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, {}) }),
        /* @__PURE__ */ jsxs5(SelectContent3, { children: [
          /* @__PURE__ */ jsx5(SelectItem3, { value: DEFAULT, children: "Role default" }),
          EFFORTS.map((x) => /* @__PURE__ */ jsx5(SelectItem3, { value: x, children: x }, x))
        ] })
      ] }) })
    ] }) : null,
    /* @__PURE__ */ jsx5(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs5(DialogFooter3, { children: [
      /* @__PURE__ */ jsx5(Button5, { disabled: act.busy, onClick: () => onClose(false), variant: "ghost", children: "Cancel" }),
      /* @__PURE__ */ jsx5(Button5, { disabled: !ready || act.busy, onClick: save, children: act.busy ? "Saving\u2026" : "Create draft" })
    ] })
  ] }) });
}
function RoleFormDialog({ initial, isNew, onClose }) {
  const [form, setForm] = useState5(() => initial ? roleToForm(initial) : emptyRoleForm());
  const [tried, setTried] = useState5(false);
  const act = useAction();
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const local = validateRoleForm(form);
  const testOnly = form.access === "test-only";
  const save = async () => {
    setTried(true);
    if (local.length) return;
    const r = await act.run(() => saveRoleDraft(buildRolePayload(form)));
    if (r.ok) onClose(true);
  };
  return /* @__PURE__ */ jsx5(Dialog3, { onOpenChange: (v) => !v && !act.busy && onClose(false), open: true, children: /* @__PURE__ */ jsxs5(DialogContent3, { className: "max-w-2xl", children: [
    /* @__PURE__ */ jsxs5(DialogHeader3, { children: [
      /* @__PURE__ */ jsx5(DialogTitle3, { children: isNew ? "New role" : `Edit ${form.name} as draft` }),
      /* @__PURE__ */ jsx5(DialogDescription3, { children: "Saved as a draft. It stays inactive until you approve it." })
    ] }),
    /* @__PURE__ */ jsx5(Field, { hint: "Lowercase letters, digits and dashes.", label: "Name", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy || !isNew, onChange: (e) => set({ name: e.target.value }), value: form.name }) }),
    /* @__PURE__ */ jsx5(Field, { label: "Description (one line)", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, onChange: (e) => set({ description: e.target.value }), value: form.description }) }),
    /* @__PURE__ */ jsxs5("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr", gap: 12 }, children: [
      /* @__PURE__ */ jsx5(Field, { label: "Harness", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: (v) => set({ harness: v }), value: form.harness, children: [
        /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, {}) }),
        /* @__PURE__ */ jsx5(SelectContent3, { children: ["codex", "devin", "hermes", "command"].map((h) => /* @__PURE__ */ jsx5(SelectItem3, { value: h, children: h }, h)) })
      ] }) }),
      /* @__PURE__ */ jsx5(Field, { label: "Access", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: (v) => set({ access: v }), value: form.access, children: [
        /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, {}) }),
        /* @__PURE__ */ jsx5(SelectContent3, { children: ACCESS_LEVELS.map((a) => /* @__PURE__ */ jsx5(SelectItem3, { value: a, children: a }, a)) })
      ] }) }),
      /* @__PURE__ */ jsx5(Field, { label: "Model", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, onChange: (e) => set({ model: e.target.value }), value: form.model }) }),
      /* @__PURE__ */ jsx5(Field, { label: "Effort", children: /* @__PURE__ */ jsxs5(Select3, { disabled: act.busy, onValueChange: (v) => set({ effort: v === DEFAULT ? "" : v }), value: form.effort || DEFAULT, children: [
        /* @__PURE__ */ jsx5(SelectTrigger3, { children: /* @__PURE__ */ jsx5(SelectValue3, {}) }),
        /* @__PURE__ */ jsxs5(SelectContent3, { children: [
          /* @__PURE__ */ jsx5(SelectItem3, { value: DEFAULT, children: "Default (medium)" }),
          EFFORTS.map((x) => /* @__PURE__ */ jsx5(SelectItem3, { value: x, children: x }, x))
        ] })
      ] }) }),
      form.harness === "hermes" ? /* @__PURE__ */ jsx5(Field, { label: "Provider", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, onChange: (e) => set({ provider: e.target.value }), value: form.provider }) }) : null,
      /* @__PURE__ */ jsx5(Field, { label: "Max attempts (1-10)", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, inputMode: "numeric", onChange: (e) => set({ max_attempts: e.target.value }), value: form.max_attempts }) }),
      /* @__PURE__ */ jsx5(Field, { label: "Timeout in seconds (60-14400)", children: /* @__PURE__ */ jsx5(Input5, { disabled: act.busy, inputMode: "numeric", onChange: (e) => set({ timeout_s: e.target.value }), value: form.timeout_s }) })
    ] }),
    /* @__PURE__ */ jsx5(Field, { label: "Soul", children: /* @__PURE__ */ jsx5(Textarea2, { disabled: act.busy, onChange: (e) => set({ soul: e.target.value }), rows: 4, value: form.soul }) }),
    /* @__PURE__ */ jsx5(Field, { label: "Instructions", children: /* @__PURE__ */ jsx5(Textarea2, { disabled: act.busy, onChange: (e) => set({ instructions: e.target.value }), rows: 6, value: form.instructions }) }),
    testOnly ? /* @__PURE__ */ jsx5(Field, { label: "Test commands", children: /* @__PURE__ */ jsx5(ListEditor, { addLabel: "Add command", disabled: act.busy, items: form.test_commands, mono: true, onChange: (v) => set({ test_commands: v }), placeholder: "pytest -q" }) }) : null,
    form.harness === "command" ? /* @__PURE__ */ jsx5(Field, { label: "Command (one argument per row)", children: /* @__PURE__ */ jsx5(ListEditor, { addLabel: "Add argument", disabled: act.busy, items: form.command, mono: true, onChange: (v) => set({ command: v }) }) }) : null,
    /* @__PURE__ */ jsx5(Field, { hint: "Names of environment variables passed to the worker, e.g. ANTHROPIC_TOKEN.", label: "Env keys", children: /* @__PURE__ */ jsx5(ListEditor, { addLabel: "Add env key", disabled: act.busy, items: form.env_keys, mono: true, onChange: (v) => set({ env_keys: v }), placeholder: "NAME_OF_VARIABLE" }) }),
    tried && local.length ? /* @__PURE__ */ jsx5(Problems, { message: "Fix these first:", problems: local }) : null,
    /* @__PURE__ */ jsx5(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs5(DialogFooter3, { children: [
      /* @__PURE__ */ jsx5(Button5, { disabled: act.busy, onClick: () => onClose(false), variant: "ghost", children: "Cancel" }),
      /* @__PURE__ */ jsx5(Button5, { disabled: act.busy, onClick: save, children: act.busy ? "Saving\u2026" : "Save as draft" })
    ] })
  ] }) });
}
function RoleDetail({ role, onClose, onChangeWorker, onEdit, onRetired }) {
  const qc = useQueryClient2();
  const [typed, setTyped] = useState5("");
  const [retireOpen, setRetireOpen] = useState5(false);
  return /* @__PURE__ */ jsx5(Dialog3, { onOpenChange: (v) => !v && onClose(), open: true, children: /* @__PURE__ */ jsxs5(DialogContent3, { className: "max-w-2xl", children: [
    /* @__PURE__ */ jsxs5(DialogHeader3, { children: [
      /* @__PURE__ */ jsxs5(DialogTitle3, { children: [
        role.name,
        " ",
        /* @__PURE__ */ jsxs5("span", { style: S.muted, children: [
          "v",
          role.version
        ] })
      ] }),
      /* @__PURE__ */ jsx5(DialogDescription3, { children: role.description })
    ] }),
    /* @__PURE__ */ jsxs5("div", { style: { display: "grid", gridTemplateColumns: "1fr 1fr 1fr", gap: 12 }, children: [
      /* @__PURE__ */ jsx5(Fact, { label: "Worker", value: workerLabel(role) }),
      /* @__PURE__ */ jsx5(Fact, { label: "Access", value: role.access }),
      /* @__PURE__ */ jsx5(Fact, { label: "Effort", value: role.effort }),
      /* @__PURE__ */ jsx5(Fact, { label: "Provider", value: role.provider }),
      /* @__PURE__ */ jsx5(Fact, { label: "Max attempts", value: role.max_attempts }),
      /* @__PURE__ */ jsx5(Fact, { label: "Timeout (s)", value: role.timeout_s })
    ] }),
    /* @__PURE__ */ jsx5(TextBlock, { label: "Soul", text: role.soul }),
    /* @__PURE__ */ jsx5(TextBlock, { label: "Instructions", text: role.instructions }),
    role.test_commands?.length ? /* @__PURE__ */ jsx5(TextBlock, { label: "Test commands", text: role.test_commands.join("\n") }) : null,
    role.env_keys?.length ? /* @__PURE__ */ jsx5(Fact, { label: "Env keys", value: role.env_keys.join(", ") }) : null,
    /* @__PURE__ */ jsxs5(DialogFooter3, { children: [
      /* @__PURE__ */ jsx5(Button5, { onClick: () => setRetireOpen(true), variant: "outline", children: "Retire" }),
      /* @__PURE__ */ jsx5(Button5, { onClick: onChangeWorker, variant: "secondary", children: "Change worker" }),
      /* @__PURE__ */ jsx5(Button5, { onClick: onEdit, children: "Edit (as draft)" })
    ] }),
    /* @__PURE__ */ jsx5(
      ConfirmDialog,
      {
        confirmLabel: "Retire role",
        description: "A retired role can no longer be used in pipelines. Type the role name to confirm.",
        destructive: true,
        onClose: () => {
          setTyped("");
          setRetireOpen(false);
        },
        onConfirm: async () => {
          mustMatch(typed, role.name);
          try {
            await retireRole(role.name, typed.trim());
          } catch (e) {
            throw new Error(errorText(e));
          }
          qc.invalidateQueries({ queryKey: [QK] });
          onRetired();
        },
        open: retireOpen,
        title: `Retire ${role.name}?`,
        children: /* @__PURE__ */ jsx5(Input5, { autoFocus: true, onChange: (e) => setTyped(e.target.value), placeholder: role.name, value: typed })
      }
    )
  ] }) });
}
function DraftCard({ draft }) {
  const [open, setOpen] = useState5(false);
  const [typed, setTyped] = useState5("");
  const qc = useQueryClient2();
  const broken = Boolean(draft.error);
  const diff = useQuery2({ queryKey: [QK, "diff", draft.name], queryFn: () => getRoleDiff(draft.name), enabled: !broken });
  return /* @__PURE__ */ jsxs5("div", { style: S.card, children: [
    /* @__PURE__ */ jsxs5("div", { style: S.between, children: [
      /* @__PURE__ */ jsxs5("div", { style: S.row, children: [
        /* @__PURE__ */ jsx5("span", { style: { ...S.text, fontWeight: 600 }, children: draft.name }),
        broken ? /* @__PURE__ */ jsx5(Badge3, { variant: "destructive", children: "invalid" }) : /* @__PURE__ */ jsx5(Badge3, { variant: "warn", children: "draft" }),
        !broken ? /* @__PURE__ */ jsxs5("span", { style: S.muted, children: [
          workerLabel(draft),
          " \xB7 ",
          draft.access
        ] }) : null
      ] }),
      broken ? null : /* @__PURE__ */ jsx5(Button5, { onClick: () => setOpen(true), size: "xs", children: "Approve\u2026" })
    ] }),
    broken ? /* @__PURE__ */ jsx5(Problems, { message: draft.error }) : null,
    !broken && diff.isPending ? /* @__PURE__ */ jsx5("div", { style: S.faint, children: "Loading diff\u2026" }) : null,
    diff.isError ? /* @__PURE__ */ jsx5(Problems, { message: errorText(diff.error) }) : null,
    diff.data ? /* @__PURE__ */ jsx5(LogView, { className: "max-h-48", children: /* @__PURE__ */ jsx5(DiffText, { text: diff.data.diff }) }) : null,
    /* @__PURE__ */ jsx5(
      ConfirmDialog,
      {
        confirmLabel: "Approve",
        description: `Approving makes ${draft.name} active, replacing the current version. Type the role name to confirm.`,
        onClose: () => {
          setTyped("");
          setOpen(false);
        },
        onConfirm: async () => {
          mustMatch(typed, draft.name);
          try {
            await approveRole(draft.name, typed.trim());
          } catch (e) {
            throw new Error(errorText(e));
          } finally {
            qc.invalidateQueries({ queryKey: [QK] });
          }
        },
        open,
        title: `Approve ${draft.name}?`,
        children: /* @__PURE__ */ jsx5(Input5, { autoFocus: true, onChange: (e) => setTyped(e.target.value), placeholder: draft.name, value: typed })
      }
    )
  ] });
}
function TeamView() {
  const roles = useRoles();
  const drafts = useDrafts();
  const [selected, setSelected] = useState5(null);
  const [mode, setMode] = useState5(null);
  const list = (roles.data || []).filter((r) => !r.error);
  const broken = (roles.data || []).filter((r) => r.error);
  const role = list.find((r) => r.name === selected) || null;
  const close = () => {
    setMode(null);
    setSelected(null);
  };
  if (roles.isError) return /* @__PURE__ */ jsx5(ErrorState2, { description: errorText(roles.error), title: "Could not load roles" });
  return /* @__PURE__ */ jsxs5("div", { style: S.page, children: [
    /* @__PURE__ */ jsxs5("div", { style: S.between, children: [
      /* @__PURE__ */ jsx5("div", { style: S.muted, children: "Drafts made by Hermes or by you stay inactive until you approve them." }),
      /* @__PURE__ */ jsxs5(Button5, { onClick: () => setMode("new"), size: "sm", children: [
        /* @__PURE__ */ jsx5(Codicon4, { name: "add" }),
        "New role"
      ] })
    ] }),
    /* @__PURE__ */ jsxs5("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsxs5("div", { style: S.section, children: [
        "Active roles (",
        list.length,
        ")"
      ] }),
      roles.isPending ? /* @__PURE__ */ jsx5("div", { style: S.faint, children: "Loading\u2026" }) : null,
      !roles.isPending && list.length === 0 ? /* @__PURE__ */ jsx5(EmptyState3, { description: "Create a role to start building pipelines.", title: "No active roles" }) : null,
      list.map((r) => /* @__PURE__ */ jsxs5(
        RowButton2,
        {
          onClick: () => {
            setSelected(r.name);
            setMode("detail");
          },
          style: { ...S.card, ...S.rowBtn, cursor: "pointer", flexDirection: "row", alignItems: "center", gap: 12 },
          children: [
            /* @__PURE__ */ jsx5("span", { style: { ...S.text, fontWeight: 600, flex: "0 0 9rem" }, children: r.name }),
            /* @__PURE__ */ jsx5("span", { style: { ...S.muted, flex: "0 0 12rem" }, children: workerLabel(r) }),
            /* @__PURE__ */ jsx5(Badge3, { variant: ACCESS_TONE[r.access] || "muted", children: r.access }),
            /* @__PURE__ */ jsxs5("span", { style: S.muted, children: [
              "v",
              r.version
            ] }),
            /* @__PURE__ */ jsx5("span", { style: { ...S.muted, flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, children: r.description })
          ]
        },
        r.name
      )),
      broken.map((r) => /* @__PURE__ */ jsx5(Problems, { message: `${r.name}: ${r.error}` }, r.name))
    ] }),
    /* @__PURE__ */ jsxs5("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsxs5("div", { style: S.section, children: [
        "Drafts awaiting approval (",
        (drafts.data || []).length,
        ")"
      ] }),
      drafts.isError ? /* @__PURE__ */ jsx5(Problems, { message: errorText(drafts.error) }) : null,
      drafts.data && drafts.data.length === 0 ? /* @__PURE__ */ jsx5("div", { style: S.faint, children: "No pending drafts." }) : null,
      (drafts.data || []).map((d) => /* @__PURE__ */ jsx5(DraftCard, { draft: d }, d.name))
    ] }),
    role && mode === "detail" ? /* @__PURE__ */ jsx5(RoleDetail, { onChangeWorker: () => setMode("worker"), onClose: close, onEdit: () => setMode("edit"), onRetired: close, role }) : null,
    role && mode === "worker" ? /* @__PURE__ */ jsx5(WorkerDialog, { onClose: () => close(), role }) : null,
    role && mode === "edit" ? /* @__PURE__ */ jsx5(RoleFormDialog, { initial: role, isNew: false, onClose: () => close() }) : null,
    mode === "new" ? /* @__PURE__ */ jsx5(RoleFormDialog, { isNew: true, onClose: () => close() }) : null
  ] });
}
function DraftBadgeCount() {
  const drafts = useDrafts();
  const n = (drafts.data || []).filter((d) => !d.error).length;
  return n > 0 ? /* @__PURE__ */ jsx5(Badge3, { variant: "warn", children: n }) : null;
}

// src/views/SettingsView.jsx
import { Fragment as Fragment4, jsx as jsx6, jsxs as jsxs6 } from "react/jsx-runtime";
var EVENT_LABEL = {
  review: "A task is ready for review",
  done: "A task is done",
  blocked: "A task is blocked",
  question: "A worker has a question for you",
  resumed: "Hermes resumed a blocked task"
};
function Row({ title, hint, children }) {
  return /* @__PURE__ */ jsxs6("div", { style: S.between, children: [
    /* @__PURE__ */ jsxs6("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx6("div", { style: S.label, children: title }),
      hint ? /* @__PURE__ */ jsx6("div", { style: S.faint, children: hint }) : null
    ] }),
    children
  ] });
}
function Health({ overview }) {
  const roles = useRoles();
  const parsed = roles.isError ? parseApiError(roles.error) : null;
  const list = (roles.data || []).filter((r) => !r.error);
  const pipelines = (overview?.pipelines || []).filter((p) => !p.error);
  return /* @__PURE__ */ jsxs6("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx6("div", { style: S.section, children: "Health" }),
    roles.isPending ? /* @__PURE__ */ jsx6("div", { style: S.faint, children: "Checking\u2026" }) : null,
    parsed?.notInstalled ? /* @__PURE__ */ jsxs6(Fragment4, { children: [
      /* @__PURE__ */ jsx6("div", { style: S.row, children: /* @__PURE__ */ jsx6(Badge4, { variant: "destructive", children: "orch backend not installed" }) }),
      /* @__PURE__ */ jsx6(Problems, { message: parsed.message })
    ] }) : null,
    parsed && !parsed.notInstalled ? /* @__PURE__ */ jsxs6(Fragment4, { children: [
      /* @__PURE__ */ jsx6(Badge4, { variant: "destructive", children: "backend not reachable" }),
      /* @__PURE__ */ jsx6(Problems, { message: errorText(roles.error) })
    ] }) : null,
    roles.data ? /* @__PURE__ */ jsxs6("div", { style: S.rowWrap, children: [
      /* @__PURE__ */ jsx6(Badge4, { variant: "success", children: "backend reachable" }),
      /* @__PURE__ */ jsxs6("span", { style: S.muted, children: [
        list.length,
        " active roles"
      ] }),
      /* @__PURE__ */ jsxs6("span", { style: S.muted, children: [
        "\xB7 ",
        pipelines.length,
        " pipelines in this project"
      ] })
    ] }) : null
  ] });
}
function CtoSettings() {
  const q2 = useQuery3({ queryKey: [QK, "settings"], queryFn: getSettings });
  const [form, setForm] = useState6(null);
  const [saved, setSaved] = useState6(false);
  const [invalid, setInvalid] = useState6("");
  const act = useAction();
  useEffect4(() => {
    if (q2.data && form === null) setForm(limitToForm(q2.data.cto_resume_limit));
  }, [q2.data, form]);
  const set = (patch) => {
    setSaved(false);
    setInvalid("");
    setForm((f) => ({ ...f, ...patch }));
  };
  const save = async () => {
    const parsed = formToLimit(form);
    if (!parsed.ok) {
      setInvalid(parsed.error);
      return;
    }
    setInvalid("");
    const r = await act.run(() => saveSettings({ cto_resume_limit: parsed.value }));
    if (r.ok) {
      setForm(limitToForm(r.value.cto_resume_limit));
      setSaved(true);
    }
  };
  return /* @__PURE__ */ jsxs6("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx6("div", { style: S.section, children: "Hermes as CTO" }),
    q2.isError ? /* @__PURE__ */ jsx6(Problems, { message: errorText(q2.error) }) : null,
    form ? /* @__PURE__ */ jsxs6("div", { style: S.col, children: [
      /* @__PURE__ */ jsx6(Field, { label: "Hermes may resume a blocked task", children: /* @__PURE__ */ jsxs6(Select4, { disabled: act.busy, onValueChange: (v) => set({ mode: v }), value: form.mode, children: [
        /* @__PURE__ */ jsx6(SelectTrigger4, { "aria-label": "Hermes resume mode", style: { maxWidth: "16rem" }, children: /* @__PURE__ */ jsx6(SelectValue4, {}) }),
        /* @__PURE__ */ jsxs6(SelectContent4, { children: [
          /* @__PURE__ */ jsx6(SelectItem4, { value: "limit", children: "Up to a limit" }),
          /* @__PURE__ */ jsx6(SelectItem4, { value: "unlimited", children: "No limit" })
        ] })
      ] }) }),
      form.mode === "limit" ? /* @__PURE__ */ jsx6(Field, { hint: "Each resume gives the worker 3 fresh tries. Your own Resume resets Hermes's count. 0 = only you can resume.", children: /* @__PURE__ */ jsxs6("div", { style: S.row, children: [
        /* @__PURE__ */ jsx6(Input6, { "aria-label": "Resume limit", disabled: act.busy, inputMode: "numeric", onChange: (e) => set({ n: e.target.value }), style: { width: "6rem" }, value: form.n }),
        /* @__PURE__ */ jsx6("span", { style: S.text, children: "times per task" })
      ] }) }) : /* @__PURE__ */ jsx6("div", { style: S.faint, children: "Hermes can keep resuming a failing task; watch the Resumed notifications." }),
      /* @__PURE__ */ jsx6(Problems, { message: invalid || act.error, problems: invalid ? void 0 : act.problems }),
      /* @__PURE__ */ jsxs6("div", { style: S.row, children: [
        /* @__PURE__ */ jsx6(Button6, { disabled: act.busy, onClick: save, children: act.busy ? "Saving\u2026" : "Save" }),
        saved ? /* @__PURE__ */ jsx6("span", { style: { ...S.muted, color: "var(--ui-green)" }, children: "Saved." }) : null
      ] })
    ] }) : q2.isPending ? /* @__PURE__ */ jsx6("div", { style: S.faint, children: "Loading\u2026" }) : null
  ] });
}
function SettingsView({ overview }) {
  const q2 = useQuery3({ queryKey: [QK, "notify"], queryFn: getNotify });
  const [cfg, setCfg] = useState6(null);
  const [saved, setSaved] = useState6(false);
  const act = useAction();
  useEffect4(() => {
    if (q2.data && cfg === null) setCfg({ ...q2.data, events: [...q2.data.events || []] });
  }, [q2.data, cfg]);
  const set = (patch) => {
    setSaved(false);
    setCfg((c) => ({ ...c, ...patch }));
  };
  const save = async () => {
    const r = await act.run(
      () => saveNotify({ macos: cfg.macos, hermes: cfg.hermes, hermes_target: (cfg.hermes_target || "").trim() || "telegram", events: cfg.events })
    );
    if (r.ok) {
      setCfg({ ...r.value, events: [...r.value.events || []] });
      setSaved(true);
    }
  };
  return /* @__PURE__ */ jsxs6("div", { style: { ...S.page, maxWidth: "40rem" }, children: [
    /* @__PURE__ */ jsxs6("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx6("div", { style: S.section, children: "Notifications" }),
      q2.isError ? /* @__PURE__ */ jsx6(Problems, { message: errorText(q2.error) }) : null,
      cfg ? /* @__PURE__ */ jsxs6("div", { style: S.col, children: [
        /* @__PURE__ */ jsx6(Row, { hint: "A banner on this Mac when something needs you.", title: "macOS notifications", children: /* @__PURE__ */ jsx6(Switch2, { checked: cfg.macos === true, disabled: act.busy, onCheckedChange: (v) => set({ macos: v === true }) }) }),
        /* @__PURE__ */ jsx6(Row, { hint: "Hermes sends the message to your messaging platform.", title: "Telegram via Hermes", children: /* @__PURE__ */ jsx6(Switch2, { checked: cfg.hermes === true, disabled: act.busy, onCheckedChange: (v) => set({ hermes: v === true }) }) }),
        /* @__PURE__ */ jsx6(Field, { hint: "Where Hermes sends it. Default: telegram.", label: "Telegram target", children: /* @__PURE__ */ jsx6(Input6, { disabled: act.busy || cfg.hermes !== true, onChange: (e) => set({ hermes_target: e.target.value }), placeholder: "telegram", style: { maxWidth: "16rem" }, value: cfg.hermes_target || "" }) }),
        /* @__PURE__ */ jsx6(Field, { label: "Notify me when", children: /* @__PURE__ */ jsx6("div", { style: S.colTight, children: NOTIFY_EVENTS.map((ev) => /* @__PURE__ */ jsxs6("label", { style: { ...S.row, ...S.text }, children: [
          /* @__PURE__ */ jsx6(
            Checkbox,
            {
              checked: cfg.events.includes(ev),
              disabled: act.busy,
              onCheckedChange: (on) => set({ events: on === true ? [...cfg.events.filter((x) => x !== ev), ev] : cfg.events.filter((x) => x !== ev) })
            }
          ),
          EVENT_LABEL[ev]
        ] }, ev)) }) }),
        /* @__PURE__ */ jsx6(Problems, { message: act.error, problems: act.problems }),
        /* @__PURE__ */ jsxs6("div", { style: S.row, children: [
          /* @__PURE__ */ jsx6(Button6, { disabled: act.busy, onClick: save, children: act.busy ? "Saving\u2026" : "Save" }),
          saved ? /* @__PURE__ */ jsx6("span", { style: { ...S.muted, color: "var(--ui-green)" }, children: "Saved." }) : null
        ] }),
        /* @__PURE__ */ jsx6("div", { style: S.faint, children: "Desktop also shows a native alert when you are away from Hermes and a task needs you." })
      ] }) : q2.isPending ? /* @__PURE__ */ jsx6("div", { style: S.faint, children: "Loading\u2026" }) : null
    ] }),
    /* @__PURE__ */ jsx6(CtoSettings, {}),
    /* @__PURE__ */ jsx6(Health, { overview })
  ] });
}

// src/views/TaskPanel.jsx
import {
  Badge as Badge5,
  Button as Button7,
  Codicon as Codicon5,
  ConfirmDialog as ConfirmDialog2,
  CopyButton,
  DisclosureCaret,
  Dialog as Dialog4,
  DialogContent as DialogContent4,
  DialogDescription as DialogDescription4,
  DialogFooter as DialogFooter4,
  DialogHeader as DialogHeader4,
  DialogTitle as DialogTitle4,
  ErrorState as ErrorState3,
  Input as Input7,
  LogView as LogView2,
  RowButton as RowButton3,
  ScrollArea as ScrollArea2,
  Textarea as Textarea3,
  useQuery as useQuery4,
  useQueryClient as useQueryClient3
} from "@hermes/plugin-sdk";
import { useEffect as useEffect5, useState as useState7 } from "react";
import { Fragment as Fragment5, jsx as jsx7, jsxs as jsxs7 } from "react/jsx-runtime";
var DOT_COLOR = {
  pass: "var(--ui-green)",
  current: "var(--ui-blue)",
  pending: "var(--ui-stroke-primary)",
  fail: "var(--ui-red)"
};
var STATUS_TONE = { draft: "outline", running: "default", waiting_cto: "warn", review: "warn", blocked: "destructive", done: "success", cancelled: "muted" };
function Dots({ task, runs }) {
  const dots = stageDots(task, runs);
  return /* @__PURE__ */ jsx7("div", { style: { ...S.rowWrap, gap: 10 }, children: (task.stages || []).map((role, i) => /* @__PURE__ */ jsxs7("div", { style: { ...S.row, gap: 4 }, title: `${role}: ${dots[i]}`, children: [
    /* @__PURE__ */ jsx7("span", { style: { width: 9, height: 9, borderRadius: "50%", background: DOT_COLOR[dots[i]], display: "inline-block" } }),
    /* @__PURE__ */ jsx7("span", { style: { ...S.muted, color: dots[i] === "current" ? "var(--ui-text-primary)" : void 0 }, children: role })
  ] }, role)) });
}
function StringList({ title, items }) {
  if (!items || items.length === 0) return null;
  return /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx7("div", { style: S.label, children: title }),
    items.map((x, i) => /* @__PURE__ */ jsxs7("div", { style: S.text, children: [
      "\u2022 ",
      x
    ] }, i))
  ] });
}
function BriefText({ text }) {
  const [open, setOpen] = useState7(false);
  const long = text.split("\n").length > 6 || text.length > 600;
  return /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx7("div", { style: { ...S.text, whiteSpace: "pre-wrap", overflowWrap: "anywhere", ...long && !open ? { maxHeight: "9em", overflow: "hidden" } : {} }, children: text }),
    long ? /* @__PURE__ */ jsx7("button", { onClick: () => setOpen((o) => !o), style: { background: "none", border: "none", padding: 0, cursor: "pointer", color: "var(--ui-accent)", font: "inherit", fontSize: "0.7rem", alignSelf: "flex-start" }, type: "button", children: open ? "Show less" : "Show more" }) : null
  ] });
}
function Briefs({ briefs, stages }) {
  const items = (stages || []).filter((role) => briefs?.[role]);
  if (items.length === 0) return null;
  return /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
    /* @__PURE__ */ jsx7("div", { style: S.section, children: "Briefs" }),
    items.map((role) => {
      const b = briefs[role];
      const where = b.source === "file" ? `file ${b.file}${b.anchor ? `#${b.anchor}` : ""}` : b.source === "text" ? "text" : "test commands only";
      return /* @__PURE__ */ jsx7("div", { style: S.card, children: /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
        /* @__PURE__ */ jsxs7("div", { style: S.row, children: [
          /* @__PURE__ */ jsx7("span", { style: { ...S.text, fontWeight: 500 }, children: role }),
          /* @__PURE__ */ jsx7("span", { style: { ...S.muted, ...S.mono, overflowWrap: "anywhere" }, children: where })
        ] }),
        b.text ? /* @__PURE__ */ jsx7(BriefText, { text: b.text }) : null,
        /* @__PURE__ */ jsx7(StringList, { items: b.test_commands, title: "Test commands" })
      ] }) }, role);
    })
  ] });
}
function RunRow({ run }) {
  const [open, setOpen] = useState7(false);
  const result = run.result || null;
  const dur = runDuration(run);
  return /* @__PURE__ */ jsxs7("div", { style: S.card, children: [
    /* @__PURE__ */ jsxs7(RowButton3, { onClick: () => setOpen((o) => !o), style: { ...S.rowBtn, ...S.row }, children: [
      /* @__PURE__ */ jsx7(DisclosureCaret, { open }),
      /* @__PURE__ */ jsxs7("span", { style: { ...S.mono, flex: 1, minWidth: 0 }, children: [
        run.run_id,
        " \xB7 ",
        run.role,
        " v",
        run.role_version ?? "?"
      ] }),
      /* @__PURE__ */ jsx7(Badge5, { variant: outcomeTone(run.outcome), children: run.outcome || "running" }),
      dur ? /* @__PURE__ */ jsx7("span", { style: S.muted, children: dur }) : null
    ] }),
    run.reason ? /* @__PURE__ */ jsx7("div", { style: { ...S.text, color: "var(--ui-text-secondary)" }, children: run.reason }) : null,
    open ? /* @__PURE__ */ jsxs7("div", { style: S.col, children: [
      result?.summary ? /* @__PURE__ */ jsx7("div", { style: S.text, children: result.summary }) : /* @__PURE__ */ jsx7("div", { style: S.faint, children: "No result summary." }),
      /* @__PURE__ */ jsx7(StringList, { items: result?.findings, title: "Findings" }),
      /* @__PURE__ */ jsx7(StringList, { items: result?.evidence, title: "Evidence" }),
      run.stdout_tail ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
        /* @__PURE__ */ jsx7("div", { style: S.label, children: "Output (tail)" }),
        /* @__PURE__ */ jsx7(LogView2, { className: "max-h-48", children: run.stdout_tail })
      ] }) : null
    ] }) : null
  ] });
}
function Chain({ chain }) {
  if (!chain) return null;
  return /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
    (chain.stages || []).map((s) => /* @__PURE__ */ jsxs7("div", { style: S.row, children: [
      /* @__PURE__ */ jsx7(Codicon5, { name: s.valid ? "pass" : "circle-slash", style: { color: s.valid ? "var(--ui-green)" : "var(--ui-red)" } }),
      /* @__PURE__ */ jsxs7("span", { style: S.text, children: [
        s.role,
        /* @__PURE__ */ jsxs7("span", { style: S.muted, children: [
          " \xB7 ",
          s.valid ? "valid for the current commit" : "not valid for the current commit"
        ] })
      ] })
    ] }, s.stage_index)),
    chain.valid ? null : /* @__PURE__ */ jsx7("div", { style: S.muted, children: chain.reason })
  ] });
}
async function confirmed(qc, fn) {
  try {
    await fn();
  } catch (e) {
    throw new Error(errorText(e));
  } finally {
    qc.invalidateQueries({ queryKey: [QK] });
  }
}
function TypedConfirm({ open, onClose, title, description, expected, confirmLabel, onDo, destructive }) {
  const qc = useQueryClient3();
  const [typed, setTyped] = useState7("");
  return /* @__PURE__ */ jsx7(
    ConfirmDialog2,
    {
      confirmLabel,
      description,
      destructive,
      onClose: () => {
        setTyped("");
        onClose();
      },
      onConfirm: async () => {
        mustMatch(typed, expected);
        await confirmed(qc, () => onDo(typed.trim()));
      },
      open,
      title,
      children: /* @__PURE__ */ jsx7(Field, { hint: `Type ${expected} to confirm.`, children: /* @__PURE__ */ jsx7(Input7, { autoFocus: true, onChange: (e) => setTyped(e.target.value), placeholder: expected, value: typed }) })
    }
  );
}
function EditDraftDialog({ open, onClose, task, pipelines, roles }) {
  const act = useAction();
  const initial = () => ({ title: task.title || "", body: task.body || "", acceptance: [...task.acceptance || []], pipeline: task.pipeline || "", briefs: briefsToForm(task.stages, task.briefs) });
  const [form, setForm] = useState7(initial);
  useEffect5(() => {
    if (open) {
      setForm(initial());
      act.clear();
    }
  }, [open]);
  const usable = pipelines.filter((p) => !p.error);
  const chosen = usable.some((p) => p.name === form.pipeline) ? form.pipeline : task.pipeline || "";
  const canSave = Boolean(form.title.trim()) && !act.busy;
  const save = async () => {
    const changes = {
      title: form.title.trim(),
      body: form.body,
      acceptance: form.acceptance.map((a) => a.trim()).filter(Boolean)
    };
    if (chosen && chosen !== task.pipeline) changes.pipeline = chosen;
    const stages = usable.find((p) => p.name === chosen)?.stages || task.stages || [];
    changes.briefs = briefsFormToPayload(stages, form.briefs);
    const res = await act.run(() => updateDraft(task.task_id, changes));
    if (res.ok) onClose();
  };
  return /* @__PURE__ */ jsx7(Dialog4, { onOpenChange: (v) => !v && !act.busy && onClose(), open, children: /* @__PURE__ */ jsxs7(DialogContent4, { className: "max-w-2xl", children: [
    /* @__PURE__ */ jsxs7(DialogHeader4, { children: [
      /* @__PURE__ */ jsx7(DialogTitle4, { children: "Edit draft" }),
      /* @__PURE__ */ jsx7(DialogDescription4, { children: "Changes apply before the task starts. Changing the pipeline resets its stages." })
    ] }),
    /* @__PURE__ */ jsx7(TaskFields, { disabled: act.busy, onChange: setForm, pipelines, roles, value: { ...form, pipeline: chosen } }),
    /* @__PURE__ */ jsx7(Problems, { message: act.error, problems: act.problems }),
    /* @__PURE__ */ jsxs7(DialogFooter4, { children: [
      /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: onClose, variant: "ghost", children: "Cancel" }),
      /* @__PURE__ */ jsx7(Button7, { disabled: !canSave, onClick: save, children: act.busy ? "Saving\u2026" : "Save" })
    ] })
  ] }) });
}
function Actions({ task, background, lastReason, summary, pipelines, roles }) {
  const act = useAction();
  const qc = useQueryClient3();
  const [answer, setAnswer] = useState7("");
  const [note, setNote] = useState7("");
  const [findings, setFindings] = useState7([""]);
  const [rejecting, setRejecting] = useState7(false);
  const [resumeOpen, setResumeOpen] = useState7(false);
  const [cancelOpen, setCancelOpen] = useState7(false);
  const [editOpen, setEditOpen] = useState7(false);
  const id = task.task_id;
  const status = task.status;
  const isDraft = laneOf({ status, run_count: summary?.run_count, active: background?.running === true }) === "draft";
  const cleanFindings = findings.map((f) => f.trim()).filter(Boolean);
  return /* @__PURE__ */ jsxs7("div", { style: S.col, children: [
    isDraft ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx7("div", { style: S.muted, children: "Draft \u2014 not started yet." }),
      /* @__PURE__ */ jsxs7("div", { style: S.rowWrap, children: [
        /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => act.run(() => startTask(id)), size: "sm", children: act.busy ? "Starting\u2026" : "Start" }),
        status === "draft" ? /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => setEditOpen(true), size: "sm", variant: "outline", children: "Edit" }) : null
      ] })
    ] }) : null,
    status === "running" && !isDraft ? background?.running ? /* @__PURE__ */ jsx7(Spinner, { label: `Working\u2026 (stage ${task.stage_role || task.stages?.[task.stage_index] || "?"})` }) : /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx7("div", { style: S.muted, children: "Waiting to start \u2014 no background run is active." }),
      /* @__PURE__ */ jsx7("div", { children: /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => act.run(() => startTask(id)), size: "sm", children: act.busy ? "Starting\u2026" : "Start run" }) })
    ] }) : null,
    status === "waiting_cto" ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx7("div", { style: S.label, children: task.pending_question?.role ? `Question from ${task.pending_question.role}` : "Question" }),
      /* @__PURE__ */ jsx7("div", { style: S.text, children: task.pending_question?.question || "The worker needs an answer." }),
      /* @__PURE__ */ jsx7(Textarea3, { disabled: act.busy, onChange: (e) => setAnswer(e.target.value), placeholder: "Your answer", rows: 3, value: answer }),
      /* @__PURE__ */ jsx7("div", { children: /* @__PURE__ */ jsx7(
        Button7,
        {
          disabled: act.busy || !answer.trim(),
          onClick: async () => {
            const r = await act.run(async () => {
              await answerTask(id, answer.trim());
              await startTask(id);
            });
            if (r.ok) setAnswer("");
          },
          size: "sm",
          children: act.busy ? "Sending\u2026" : "Answer"
        }
      ) })
    ] }) : null,
    status === "review" ? /* @__PURE__ */ jsxs7("div", { style: S.col, children: [
      /* @__PURE__ */ jsx7(Field, { label: "Accept (optional note)", children: /* @__PURE__ */ jsx7(Input7, { disabled: act.busy, onChange: (e) => setNote(e.target.value), placeholder: "Note", value: note }) }),
      /* @__PURE__ */ jsxs7("div", { style: S.rowWrap, children: [
        /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => act.run(() => acceptTask(id, note.trim())), size: "sm", children: "Accept" }),
        /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => setRejecting((r) => !r), size: "sm", variant: "outline", children: "Reject\u2026" })
      ] }),
      rejecting ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
        /* @__PURE__ */ jsx7("div", { style: S.label, children: "What needs to change?" }),
        findings.map((f, i) => /* @__PURE__ */ jsxs7("div", { style: S.row, children: [
          /* @__PURE__ */ jsx7(Input7, { disabled: act.busy, onChange: (e) => setFindings(findings.map((x, n) => n === i ? e.target.value : x)), style: { flex: 1 }, value: f }),
          /* @__PURE__ */ jsx7(
            Button7,
            {
              "aria-label": "Remove finding",
              disabled: act.busy || findings.length === 1,
              onClick: () => setFindings(findings.filter((_, n) => n !== i)),
              size: "icon-xs",
              variant: "ghost",
              children: /* @__PURE__ */ jsx7(Codicon5, { name: "close" })
            }
          )
        ] }, i)),
        /* @__PURE__ */ jsxs7("div", { style: S.rowWrap, children: [
          /* @__PURE__ */ jsxs7(Button7, { disabled: act.busy, onClick: () => setFindings([...findings, ""]), size: "xs", variant: "outline", children: [
            /* @__PURE__ */ jsx7(Codicon5, { name: "add" }),
            "Add finding"
          ] }),
          /* @__PURE__ */ jsx7(
            Button7,
            {
              disabled: act.busy || cleanFindings.length === 0,
              onClick: async () => {
                const r = await act.run(async () => {
                  await rejectTask(id, cleanFindings);
                  await startTask(id);
                });
                if (r.ok) {
                  setRejecting(false);
                  setFindings([""]);
                }
              },
              size: "xs",
              variant: "destructive",
              children: "Send back"
            }
          )
        ] })
      ] }) : null
    ] }) : null,
    status === "blocked" ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
      /* @__PURE__ */ jsx7("div", { style: S.label, children: "Blocked" }),
      /* @__PURE__ */ jsx7("div", { style: S.text, children: lastReason || (task.last_findings?.length ? task.last_findings.join("; ") : "See the runs below for details.") }),
      /* @__PURE__ */ jsx7("div", { children: /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => setResumeOpen(true), size: "sm", children: "Resume\u2026" }) })
    ] }) : null,
    /* @__PURE__ */ jsx7(Problems, { message: act.error, problems: act.problems }),
    status !== "done" && status !== "cancelled" ? /* @__PURE__ */ jsx7("div", { children: /* @__PURE__ */ jsx7(Button7, { disabled: act.busy, onClick: () => setCancelOpen(true), size: "sm", variant: "outline", children: "Cancel task" }) }) : null,
    /* @__PURE__ */ jsx7(EditDraftDialog, { onClose: () => setEditOpen(false), open: editOpen, pipelines, roles, task }),
    /* @__PURE__ */ jsx7(
      TypedConfirm,
      {
        confirmLabel: "Resume",
        description: "Resuming resets the attempts for the current stage and starts it again.",
        expected: id,
        onClose: () => setResumeOpen(false),
        onDo: async (typed) => {
          await resumeTask(id, typed);
          await startTask(id);
        },
        open: resumeOpen,
        title: "Resume this task?"
      }
    ),
    /* @__PURE__ */ jsx7(
      ConfirmDialog2,
      {
        confirmLabel: "Cancel task",
        cancelLabel: "Keep it",
        description: "The task stops and its Kanban card is archived. The worktree and run history are kept.",
        destructive: true,
        onClose: () => setCancelOpen(false),
        onConfirm: async () => {
          await confirmed(qc, () => cancelTask(id, "cancelled by the owner from Desktop"));
        },
        open: cancelOpen,
        title: "Cancel this task?"
      }
    )
  ] });
}
function TaskPanel({ taskId, onClose, pipelines = [], roles = [] }) {
  const q2 = useQuery4({
    queryKey: [QK, "task", taskId],
    queryFn: () => getTask(taskId),
    refetchInterval: () => typeof document !== "undefined" && document.hidden ? false : 5e3
  });
  const d = q2.data;
  return /* @__PURE__ */ jsxs7(
    "div",
    {
      style: {
        width: "27rem",
        flex: "0 0 27rem",
        minHeight: 0,
        display: "flex",
        flexDirection: "column",
        borderLeft: "1px solid var(--ui-stroke-secondary)"
      },
      children: [
        /* @__PURE__ */ jsxs7("div", { style: { ...S.between, padding: "10px 12px", borderBottom: "1px solid var(--ui-stroke-secondary)" }, children: [
          /* @__PURE__ */ jsxs7("span", { style: S.section, children: [
            "Task ",
            taskId
          ] }),
          /* @__PURE__ */ jsx7(Button7, { "aria-label": "Close panel", onClick: onClose, size: "icon-xs", variant: "ghost", children: /* @__PURE__ */ jsx7(Codicon5, { name: "close" }) })
        ] }),
        /* @__PURE__ */ jsx7(ScrollArea2, { style: { flex: 1, minHeight: 0 }, children: /* @__PURE__ */ jsxs7("div", { style: { ...S.col, padding: 12, gap: 16 }, children: [
          q2.isError ? /* @__PURE__ */ jsx7(ErrorState3, { description: errorText(q2.error), title: "Could not load the task" }) : null,
          q2.isPending ? /* @__PURE__ */ jsx7(Spinner, { label: "Loading\u2026" }) : null,
          d ? /* @__PURE__ */ jsxs7(Fragment5, { children: [
            /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
              /* @__PURE__ */ jsx7("div", { style: { fontSize: "0.95rem", fontWeight: 600, overflowWrap: "anywhere" }, children: d.title }),
              /* @__PURE__ */ jsxs7("div", { style: S.rowWrap, children: [
                /* @__PURE__ */ jsx7(Badge5, { variant: STATUS_TONE[d.status] || "muted", children: statusLabel(d.status) }),
                d.rework_count > 0 ? /* @__PURE__ */ jsxs7(Badge5, { variant: "warn", children: [
                  "rework \xD7",
                  d.rework_count
                ] }) : null,
                /* @__PURE__ */ jsxs7("span", { style: S.muted, children: [
                  "updated ",
                  ago(d.updated_at)
                ] })
              ] }),
              d.summary?.cto_resumes > 0 ? /* @__PURE__ */ jsx7("div", { style: S.faint, children: d.summary.cto_resume_limit == null ? `Hermes resumed ${d.summary.cto_resumes} times (no limit)` : `Hermes resumed ${d.summary.cto_resumes}/${d.summary.cto_resume_limit}` }) : null,
              /* @__PURE__ */ jsxs7("div", { style: { ...S.row, ...S.mono, color: "var(--ui-text-secondary)" }, children: [
                /* @__PURE__ */ jsx7(Codicon5, { name: "git-branch" }),
                /* @__PURE__ */ jsx7("span", { style: { overflowWrap: "anywhere" }, children: d.branch || "\u2014" })
              ] }),
              d.summary?.head10 ? /* @__PURE__ */ jsxs7("div", { style: { ...S.row, ...S.mono, color: "var(--ui-text-secondary)" }, children: [
                /* @__PURE__ */ jsxs7("span", { children: [
                  "head ",
                  d.summary.head10
                ] }),
                /* @__PURE__ */ jsx7(CopyButton, { appearance: "icon", buttonSize: "icon-xs", label: "Copy commit", text: d.summary.head10 })
              ] }) : null,
              /* @__PURE__ */ jsx7(Dots, { runs: d.runs, task: d })
            ] }),
            /* @__PURE__ */ jsx7(Actions, { background: d.background, pipelines, roles, summary: d.summary, lastReason: [...d.runs || []].reverse().find((r) => r.reason)?.reason, task: { ...d, stage_role: d.summary?.stage_role } }),
            d.policy?.violations?.length ? /* @__PURE__ */ jsx7(Problems, { message: "Standing rules violated", problems: d.policy.violations, tone: "warn" }) : null,
            /* @__PURE__ */ jsx7(Briefs, { briefs: d.briefs, stages: d.stages }),
            /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
              /* @__PURE__ */ jsxs7("div", { style: S.section, children: [
                "Runs (",
                d.runs?.length || 0,
                ")"
              ] }),
              (d.runs || []).length === 0 ? /* @__PURE__ */ jsx7("div", { style: S.faint, children: "No runs yet." }) : null,
              [...d.runs || []].reverse().map((r) => /* @__PURE__ */ jsx7(RunRow, { run: r }, r.run_id))
            ] }),
            /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
              /* @__PURE__ */ jsx7("div", { style: S.section, children: "Chain" }),
              /* @__PURE__ */ jsx7(Chain, { chain: d.chain })
            ] }),
            d.body ? /* @__PURE__ */ jsxs7("div", { style: S.colTight, children: [
              /* @__PURE__ */ jsx7("div", { style: S.section, children: "Description" }),
              /* @__PURE__ */ jsx7("div", { style: { ...S.text, whiteSpace: "pre-wrap" }, children: d.body }),
              /* @__PURE__ */ jsx7(StringList, { items: d.acceptance, title: "Acceptance criteria" })
            ] }) : null
          ] }) : null
        ] }) })
      ]
    }
  );
}

// src/plugin.jsx
import { jsx as jsx8, jsxs as jsxs8 } from "react/jsx-runtime";
var ID = "orch";
var PATH = "/orch";
var POLL_MS = 5e3;
var TABS = [
  { id: "board", label: "Board" },
  { id: "team", label: "Team" },
  { id: "pipelines", label: "Pipelines" },
  { id: "rules", label: "Rules" },
  { id: "settings", label: "Settings" }
];
var seen = /* @__PURE__ */ new Map();
var pageMounted = 0;
function observe(key, projectName, tasks) {
  const prev = seen.get(key) ?? null;
  seen.set(key, snapshotStatuses(tasks));
  for (const t of statusTransitions(prev, tasks)) osNotify(notifyText(t, projectName));
}
async function backgroundPoll() {
  if (pageMounted > 0) return;
  const profile = host.state.profile.get();
  if (isRoleProfile(profile)) return;
  const all = listProjects(await host.request("projects.list", { profile }));
  for (const project of all.filter((p) => p.board)) {
    try {
      const overview = await getOverview(project.slug);
      observe(`${profile}|${project.slug}`, project.name, overview?.tasks || []);
    } catch {
    }
  }
}
var choiceKey = (profile) => `hermes.orch.project.${profile || "default"}`;
function readChoice(profile) {
  try {
    return window.localStorage.getItem(choiceKey(profile));
  } catch {
    return null;
  }
}
function saveChoice(profile, id) {
  try {
    window.localStorage.setItem(choiceKey(profile), id);
  } catch {
  }
}
function ProjectPicker({ projects, project, onPick }) {
  if (!projects.length) return /* @__PURE__ */ jsx8("span", { style: { fontSize: "0.875rem", fontWeight: 600 }, children: "Engineering" });
  return /* @__PURE__ */ jsx8("div", { style: { minWidth: 200 }, children: /* @__PURE__ */ jsxs8(Select5, { onValueChange: onPick, value: project ? project.id : void 0, children: [
    /* @__PURE__ */ jsx8(SelectTrigger5, { "aria-label": "Project", children: /* @__PURE__ */ jsx8(SelectValue5, { placeholder: "Choose a project" }) }),
    /* @__PURE__ */ jsx8(SelectContent5, { children: projects.map((p) => /* @__PURE__ */ jsxs8(SelectItem5, { value: p.id, children: [
      p.name,
      p.board ? "" : " (no board)"
    ] }, p.id)) })
  ] }) });
}
function TopBar({ projects, project, onPick, tab, onTab }) {
  return /* @__PURE__ */ jsxs8("div", { style: { ...S.between, padding: "8px 16px", borderBottom: "1px solid var(--ui-stroke-secondary)" }, children: [
    /* @__PURE__ */ jsxs8("div", { style: { ...S.row, gap: 10, minWidth: 0 }, children: [
      /* @__PURE__ */ jsx8(ProjectPicker, { onPick, project, projects }),
      project?.board ? /* @__PURE__ */ jsxs8("span", { style: S.muted, children: [
        "board ",
        project.board
      ] }) : null
    ] }),
    /* @__PURE__ */ jsx8(Tabs, { onValueChange: onTab, value: tab, children: /* @__PURE__ */ jsx8(TabsList, { children: TABS.map((t) => /* @__PURE__ */ jsxs8(TabsTrigger, { value: t.id, children: [
      t.label,
      t.id === "team" ? /* @__PURE__ */ jsx8(DraftBadgeCount, {}) : null
    ] }, t.id)) }) })
  ] });
}
function Page() {
  const profile = useValue(host.state.profile);
  const roleProfile = isRoleProfile(profile);
  const [tab, setTab] = useState8("board");
  const [selectedId, setSelectedId] = useState8(null);
  const [chosenId, setChosenId] = useState8(() => readChoice(profile));
  useEffect6(() => {
    pageMounted += 1;
    return () => {
      pageMounted -= 1;
    };
  }, []);
  const projects = useQuery5({
    queryKey: [QK, "projects", profile],
    queryFn: () => host.request("projects.list", { profile }),
    enabled: !roleProfile,
    refetchInterval: POLL_MS
  });
  useEffect6(() => {
    setChosenId(readChoice(profile));
  }, [profile]);
  const allProjects = listProjects(projects.data);
  const project = pickProject(projects.data, chosenId);
  const onPick = (id) => {
    saveChoice(profile, id);
    setChosenId(id);
  };
  const slug = project?.slug ?? null;
  const hasBoard = Boolean(project?.board);
  const overview = useQuery5({
    queryKey: [QK, "overview", profile, slug],
    queryFn: async () => {
      const data = await getOverview(slug);
      observe(`${profile}|${slug}`, project.name, data?.tasks || []);
      return data;
    },
    enabled: !roleProfile && Boolean(slug) && hasBoard,
    refetchInterval: POLL_MS
  });
  useEffect6(() => {
    setSelectedId(null);
  }, [slug, profile]);
  if (roleProfile) {
    return /* @__PURE__ */ jsx8(EmptyState4, { description: ROLE_PROFILE_MESSAGE, title: ROLE_PROFILE_TITLE });
  }
  if (projects.isError) return /* @__PURE__ */ jsx8(ErrorState4, { description: errorText(projects.error), title: "Could not load projects" });
  if (projects.isPending) return /* @__PURE__ */ jsx8(EmptyState4, { title: "Loading\u2026" });
  const notInstalled = overview.isError && parseApiError(overview.error).notInstalled;
  const noProject = !project;
  const needsProject = tab === "board" || tab === "pipelines" || tab === "rules";
  let body;
  if (noProject && needsProject) {
    body = /* @__PURE__ */ jsx8(EmptyState4, { description: "Choose a project in the menu at the top left.", title: "No project selected" });
  } else if (notInstalled) {
    body = /* @__PURE__ */ jsx8(
      ErrorState4,
      {
        description: `${parseApiError(overview.error).message}. Install the orch backend plugin, then reload Hermes.`,
        title: "orch backend not installed"
      }
    );
  } else if (tab === "board") {
    body = /* @__PURE__ */ jsxs8("div", { style: { display: "flex", flex: 1, minHeight: 0 }, children: [
      /* @__PURE__ */ jsxs8("div", { style: { flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }, children: [
        overview.isError ? /* @__PURE__ */ jsx8(ErrorState4, { description: errorText(overview.error), title: "Could not load the board" }) : null,
        /* @__PURE__ */ jsx8(BoardView, { onSelect: setSelectedId, overview: overview.data, project, selectedId })
      ] }),
      selectedId ? /* @__PURE__ */ jsx8(TaskPanel, { onClose: () => setSelectedId(null), pipelines: overview.data?.pipelines || [], roles: overview.data?.roles || [], taskId: selectedId }) : null
    ] });
  } else if (tab === "team") {
    body = /* @__PURE__ */ jsx8("div", { style: { flex: 1, minHeight: 0, overflow: "auto" }, children: /* @__PURE__ */ jsx8(TeamView, {}) });
  } else if (tab === "pipelines") {
    body = /* @__PURE__ */ jsx8("div", { style: { flex: 1, minHeight: 0, overflow: "auto" }, children: hasBoard ? /* @__PURE__ */ jsx8(PipelinesView, { overview: overview.data, project }) : /* @__PURE__ */ jsx8(EmptyState4, { description: "Create the board on the Board tab first.", title: "No board yet" }) });
  } else if (tab === "rules") {
    body = /* @__PURE__ */ jsx8("div", { style: { flex: 1, minHeight: 0, overflow: "auto" }, children: /* @__PURE__ */ jsx8(RulesView, { project }) });
  } else {
    body = /* @__PURE__ */ jsx8("div", { style: { flex: 1, minHeight: 0, overflow: "auto" }, children: /* @__PURE__ */ jsx8(SettingsView, { overview: overview.data }) });
  }
  return /* @__PURE__ */ jsxs8("div", { style: { display: "flex", flexDirection: "column", height: "100%", minHeight: 0, color: "var(--ui-text-primary)" }, children: [
    /* @__PURE__ */ jsx8(TopBar, { onPick, onTab: setTab, project, projects: allProjects, tab }),
    body
  ] });
}
var plugin_default = {
  id: ID,
  name: "Engineering",
  description: "Run your engineering roles and pipelines: board, team, pipelines, rules and notifications.",
  defaultEnabled: true,
  register(ctx2) {
    bind(ctx2, () => host.state.profile.get());
    ctx2.register({
      id: "page",
      area: ROUTES_AREA,
      data: { path: PATH },
      title: "Engineering",
      render: () => /* @__PURE__ */ jsx8(Page, {})
    });
    ctx2.register({
      id: "nav",
      area: SIDEBAR_NAV_AREA,
      order: 51,
      data: { codicon: "rocket", label: "Engineering", path: PATH }
    });
    const timer = setInterval(() => {
      backgroundPoll().catch(() => {
      });
    }, POLL_MS);
    ctx2.onDispose(() => clearInterval(timer));
  }
};
export {
  plugin_default as default
};
