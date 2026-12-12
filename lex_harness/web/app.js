"use strict";

const el = (id) => document.getElementById(id);
const names = { home: "工作台", compose: "新建任务", tasks: "任务与核验", task: "任务详情",
  library: "法律知识库", research: "研究项目", study: "间隔复习", settings: "设置" };
const dateStates = { effective: "符合所载有效期", historical: "历史版本", future: "待生效版本", unknown: "效力日期待核对", not_applicable: "资料" };
const doiStatus = { matched: "DOI 元数据匹配", metadata_mismatch: "DOI 元数据不一致", not_found: "Crossref 未查到 DOI" };
const claimKinds = { legal: "法律规范", case: "案例", scholarship: "学术观点", fact: "事实", inference: "推断", interpretation: "法律解释" };
let session;
let routeSequence = 0;
let polling;

function node(tag, options = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "class") element.className = value;
    else if (key === "click") element.addEventListener("click", () => safe(value));
    else if (key === "submit") bind(element, "submit", value);
    else if (value !== null) element.setAttribute(key, value);
  }
  element.append(...children.filter(child => child !== null && child !== undefined));
  return element;
}

function notice(message, error = false) {
  const box = el("notice");
  box.hidden = !message;
  box.classList.toggle("error", error);
  box.textContent = message || "";
}

async function safe(action) {
  try {
    await action();
  } catch (error) {
    notice(error.message, true);
  }
}

async function api(path, payload) {
  const options = payload === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Lex-Request": session.csrf },
    body: JSON.stringify(payload)
  };
  const result = await fetch("/api/" + path, options);
  if (result.status === 401) location.replace("/");
  if (!result.headers.get("Content-Type")?.includes("application/json")) throw new Error("工作台服务未返回有效响应。");
  const value = await result.json();
  if (!result.ok) throw new Error(value.error || "工作台请求失败。");
  return value;
}

function bind(form, _event, action) {
  form.addEventListener("submit", event => {
    event.preventDefault();
    const buttons = Array.from(form.querySelectorAll("button[type=submit],button:not([type])"));
    buttons.forEach(button => { button.disabled = true; });
    safe(async () => {
      notice("");
      try {
        await action(form, new FormData(form));
      } finally {
        buttons.forEach(button => { button.disabled = false; });
      }
    });
  });
}

function select(target, values, initial = null) {
  const input = typeof target === "string" ? el(target) : target;
  const old = input.value;
  const entries = Object.entries(values);
  if (initial !== null) entries.unshift(["", initial]);
  input.replaceChildren(...entries.map(([value, label]) => node("option", { value }, label)));
  if (entries.some(([value]) => value === old)) input.value = old;
  return input;
}

function titleLine(title, hint) {
  return node("span", {}, node("strong", {}, title), hint ? node("small", {}, hint) : null);
}

function badge(value, level = "") {
  return node("span", { class: "badge " + level }, value);
}

function rowLink(to, title, meta, flag) {
  return node("a", { href: to, class: "row" }, titleLine(title, meta), flag);
}

function empty(text, go = null) {
  return node("div", { class: "empty" }, go ? node("a", { href: go }, text) : text);
}

function section(title, ...contents) {
  return node("article", { class: "panel padding" }, node("h2", {}, title), ...contents);
}

function set(id, value) {
  el(id).textContent = value;
}

function show(id, items, fallback) {
  el(id).replaceChildren(...(items.length ? items : [fallback]));
}

function stateBadge(state) {
  const level = ["unverified", "awaiting_review", "interrupted"].includes(state) ? "warn" : state === "error" ? "error" : "";
  return badge(session.states[state] || state, level);
}

function fields(data, flags = []) {
  const entry = Object.fromEntries(data);
  for (const flag of flags) entry[flag] = data.has(flag);
  return entry;
}

function button(label, action, style = "secondary") {
  return node("button", { type: "button", class: style, click: action }, label);
}

function field(label, control) {
  control.setAttribute("aria-label", label);
  return node("label", {}, label, control);
}

function submit(label) {
  return node("button", { type: "submit" }, label);
}

function link(label, href) {
  return node("a", { class: "button secondary", href }, label);
}

function taskRow(task) {
  return rowLink("#task/" + task.id, task.question, `${session.kinds[task.kind]} · ${task.on_date}`, stateBadge(task.state));
}

async function home() {
  const [tasks, sources, projects, cards] = await Promise.all([api("tasks"), api("sources"), api("projects"), api("study/cards?due=1")]);
  set("count-sources", sources.length);
  set("count-pending", tasks.filter(task => ["unverified", "awaiting_review"].includes(task.state)).length);
  set("count-projects", projects.filter(project => project.stage !== "archived").length);
  set("count-cards", cards.length);
  show("recent-tasks", tasks.slice(0, 4).map(taskRow), empty("还没有任务 · 新建一个任务", "#compose"));
}

async function taskForm(kind, project) {
  const data = await Promise.all([api("projects"), api("settings")]);
  select("task-project", Object.fromEntries(data[0].filter(p => p.stage !== "archived").map(p => [p.id, p.title])), "不关联项目");
  const form = el("task-form");
  if (kind && session.kinds[kind]) form.elements.kind.value = kind;
  if (project) form.elements.project_id.value = project;
  form.elements.on_date.value ||= session.date;
  const backend = form.elements.backend;
  backend.options[1].disabled = session.preview || !data[1].model.name;
  if (backend.options[1].disabled) backend.value = "offline";
  const refresh = () => {
    el("method-field").hidden = form.elements.kind.value !== "reason";
    el("template-field").hidden = form.elements.kind.value !== "document";
    const retrieval = form.elements.retrieval;
    retrieval.options[1].disabled = !data[1].model.embedding || Boolean(form.elements.project_id.value) || session.preview;
    if (retrieval.options[1].disabled) retrieval.value = "fulltext";
    const reasoning = form.elements.reasoning_mode;
    el("reasoning-mode-field").hidden = backend.value !== "model" || form.elements.kind.value !== "reason" || retrieval.value !== "fulltext";
    if (el("reasoning-mode-field").hidden) reasoning.value = "linear";
    el("remote-confirmation").hidden = backend.value !== "model" || data[1].model.local;
    if (el("remote-confirmation").hidden) form.elements.share_remote.checked = false;
  };
  form.onchange = refresh;
  refresh();
}

function citationFrom(passage, quote) {
  return { passage_id: passage.id, identifier: passage.identifier, version: passage.version, locator: passage.locator,
    relation: "support", quote: quote || passage.text.slice(0, 150) };
}

function draftEditor(task) {
  const draft = task.draft || { claims: [], counterarguments: [], assumptions: [], open_questions: [] };
  const editor = node("textarea", { rows: "16", class: "code", spellcheck: "false", required: "" });
  const read = () => JSON.parse(editor.value);
  const write = value => { editor.value = JSON.stringify(value, null, 2); };
  write(draft);
  const form = node("form", { class: "form", submit: async () => {
    await api(`tasks/${task.id}/draft`, read());
    await taskDetail(task.id, routeSequence);
    notice("已保存草稿并重新核验。");
  } },
  field("结构化草稿（JSON）", editor),
  node("small", { class: "muted" }, "填写适用章节、论点、引文、前提、反方回应和待查事项。"),
  node("div", { class: "actions" },
    button("添加论点结构", () => {
      const data = read();
      let index = data.claims.length + 1;
      while (data.claims.some(claim => claim.id === "C" + index)) index += 1;
      data.claims.push({ id: "C" + index, kind: "legal", text: "", section: Object.keys(task.sections)[0], citations: [], premises: [] });
      write(data);
      editor.focus();
    }),
    button("添加反方结构", () => {
      const data = read();
      data.counterarguments.push({ claim_id: data.claims.at(-1)?.id || "", position: "", response: "", citations: [] });
      write(data);
      editor.focus();
    }),
    submit("保存并程序核验")));
  const evidence = task.context?.evidence ?? [];
  const insert = (passage) => {
    const data = read();
    if (!data.claims.length) throw new Error("请先添加论点，再插入引文。");
    data.claims.at(-1).citations.push(citationFrom(passage, window.getSelection()?.toString().trim()));
    write(data);
    notice("已插入最后一项论点。请核对引文边界与引用关系。");
  };
  return section("草稿与论点",
    node("details", {}, node("summary", {}, "查看适用章节与论点类别"),
      node("p", {}, Object.entries(task.sections).map(([key, label]) => `${key} · ${label}`).join("； ")),
      node("p", {}, Object.entries(claimKinds).map(([key, label]) => `${key} · ${label}`).join("； "))),
    evidence.length ? node("details", {}, node("summary", {}, "插入检索所得引文"),
      ...evidence.map(item => node("div", { class: "result" }, node("h3", {}, item.title + " · " + item.locator),
        node("blockquote", {}, item.text), button("引入最后一条论点", () => insert(item))))) : null,
    form);
}

function reviewForm(task, audit) {
  const confirmations = task.draft.claims.map(claim => field(`${claim.id} · ${claim.text}`,
    node("textarea", { name: "claim_" + claim.id, rows: "2", maxlength: "2500", required: "" })));
  return section("逐项人工复核",
    node("form", { class: "form", submit: async (_form, data) => {
      const claims = Object.fromEntries(task.draft.claims.map(claim => [claim.id, data.get("claim_" + claim.id)]));
      await api(`tasks/${task.id}/approve`, {
        reviewer: data.get("reviewer"), note: data.get("note"), claims, draft_hash: audit.draft_hash,
        counterarguments_checked: data.has("counter"), assumptions_checked: data.has("assumptions")
      });
      await taskDetail(task.id, routeSequence);
      notice("已记录人工复核。");
    } },
    field("复核人", node("input", { name: "reviewer", required: "" })),
    ...confirmations,
    field("复核总说明", node("textarea", { name: "note", rows: "3", required: "" })),
    node("label", { class: "check" }, node("input", { type: "checkbox", name: "counter", required: "" }), "已核对反方及回应的覆盖性"),
    node("label", { class: "check" }, node("input", { type: "checkbox", name: "assumptions", required: "" }), "已核对假设及事实来源"),
    submit("确认人工复核")));
}

function auditView(task) {
  const audit = task.audit;
  if (!audit) return null;
  return section("独立核验记录",
    node("p", {}, stateBadge(task.state)),
    audit.issues.length ? node("ul", {}, ...audit.issues.map(issue =>
      node("li", {}, `${issue.claim_id ? issue.claim_id + " · " : ""}${issue.detail}`))) :
      node("p", { class: "muted" }, "程序已检查来源、引文和引用结构。论点的实质支持与反方覆盖由人工复核。"),
    node("details", {}, node("summary", {}, `逐条引文（${audit.citations.length}）`),
      ...audit.citations.map(item => node("div", { class: "result" },
        node("p", {}, `${item.claim_id} · ${item.citation.identifier} · ${item.citation.locator} `,
          badge(item.status === "matched" ? "引文匹配" : "未核验", item.status === "matched" ? "" : "warn")),
        node("blockquote", {}, item.citation.quote)))));
}

async function taskDetail(id, sequence) {
  if (!/^[a-f0-9]{32}$/.test(id || "")) throw new Error("任务地址无效。");
  const task = await api("tasks/" + id);
  if (sequence !== routeSequence) return;
  const kind = session.kinds[task.kind];
  set("task-detail-title", kind);
  const active = ["queued", "running", "error", "interrupted"].includes(task.state);
  const actions = [stateBadge(task.state)];
  if (task.draft) actions.push(link("导出 Markdown", `/api/tasks/${id}/export`));
  if (["queued", "error", "interrupted"].includes(task.state)) actions.push(button("继续执行", async () => {
    await api(`tasks/${id}/run`, {});
    await taskDetail(id, sequence);
  }));
  if (task.draft && !active && task.state !== "complete") actions.push(button("重新核验", async () => {
    await api(`tasks/${id}/recheck`, {});
    await taskDetail(id, sequence);
  }));
  el("task-actions").replaceChildren(...actions);
  const record = section("任务与资料",
    node("p", {}, task.question), node("p", { class: "muted" }, `适用日期 · ${task.on_date}　检查点 · ${task.stage}/3`),
    task.error ? node("p", { class: "notice error" }, task.error) : null,
    node("details", {}, node("summary", {}, "执行日志"),
      node("ul", {}, ...task.log.map(entry => node("li", {}, entry.created + " · " + ({ queued: "创建", started: "执行", retrieve: "检索",
        compose: "起草", counterarguments: "记录反方", audit: "程序核验", error: "错误", approved: "人工复核", rechecked: "重新核验", draft_revised: "修订草稿" }[entry.event] || entry.event))))),
    task.context ? node("details", {}, node("summary", {}, `检索资料（${task.context.evidence.length}）`),
      ...task.context.evidence.map(item => node("div", { class: "result" }, node("h3", {}, item.title + " · " + item.locator),
        node("p", { class: "muted" }, dateStates[item.date_state]), node("blockquote", {}, item.text)))) : null);
  const side = node("div", {}, record, auditView(task),
    task.state === "awaiting_review" ? reviewForm(task, task.audit) : null);
  const contents = (!active || task.state === "error") && task.stage > 0 && task.state !== "complete" ?
    node("div", { class: "detail-grid" }, draftEditor(task), side) : side;
  if (task.state === "complete") contents.append(section("人工复核记录", node("p", {}, task.review.reviewer + " · " + task.review.at),
    node("p", {}, task.review.note), node("ul", {}, ...Object.entries(task.review.claims).map(([key, value]) => node("li", {}, key + " · " + value)))));
  el("task-detail").replaceChildren(contents);
  clearTimeout(polling);
  if (task.state === "running" || task.state === "queued") polling = setTimeout(() => safe(() => taskDetail(id, sequence)), 1100);
}

function publicLink(url) {
  if (!url || !/^https?:\/\//i.test(url)) return null;
  return node("a", { href: url, class: "subtle-link", target: "_blank", rel: "noopener noreferrer" }, "查看出处 ↗");
}

function passageView(item, searchable = true) {
  return node("article", { class: "result" }, node("h3", {}, item.title + " · " + item.locator),
    node("p", { class: "muted" }, `${session.categories[item.category]} · ${item.version} · ${dateStates[item.date_state] || "原文"} `,
      badge(item.replacement_id ? "已有校订版" : item.attestation ? "来源已人工核对" : "来源未核验",
        item.replacement_id || !item.attestation ? "warn" : "")),
    node("blockquote", {}, item.text),
    node("details", {}, node("summary", {}, "出处与片段指纹"), node("p", {}, `片段 ID · ${item.id}`),
      node("p", {}, `SHA-256 · ${item.passage_hash}`), publicLink(item.url)),
    node("div", { class: "actions" }, searchable ? link("查看来源", "#library/" + item.source_id) : null,
      button("从片段建立复习卡", async () => {
        const value = await api("study/split", { passage_id: item.id });
        notice(`已创建 ${value.ids.length} 张卡片。`);
      })));
}

async function library(id) {
  const data = await api("sources");
  show("source-list", data.map(item => rowLink("#library/" + item.id, item.title,
    `${session.categories[item.category]} · ${item.version}`,
    badge(item.replacement_id ? "已有校订版" : item.attestation ? "人工核对" : "未核验",
      item.replacement_id || !item.attestation ? "warn" : ""))), empty("暂无资料，可从右侧导入。"));
  if (!id) {
    el("source-detail").replaceChildren();
    return;
  }
  const item = data.find(source => source.id === id);
  if (!item) throw new Error("来源不存在。");
  const entries = await api("sources/" + id);
  const isLegal = ["law", "interpretation"].includes(item.category) && !item.replacement_id;
  const changes = isLegal ? await api(`sources/${id}/period`) : [];
  const period = isLegal ? node("details", {}, node("summary", {}, "更新法律有效区间"),
    node("form", { class: "form", submit: async (_form, values) => {
      await api(`sources/${id}/period`, fields(values));
      await library(id);
      notice("已保存效力变更。请按更新后的区间重新核对来源。");
    } },
    field("开始生效日期", node("input", { type: "date", name: "start", value: item.start || "", required: "" })),
    field("终止生效日期", node("input", { type: "date", name: "end", value: item.end || "" })),
    field("效力变更出处与说明", node("textarea", { name: "note", required: "", rows: "2" })),
    submit("保存效力变更")),
    ...changes.map(entry => node("p", {}, `${entry.created} · ${entry.note} · ${entry.previous_start || "未载"}–${entry.previous_end || "未载"} → ${entry.next_start || "未载"}–${entry.next_end || "未载"}`))) : null;
  const attest = node("form", { class: "form", submit: async (_form, values) => {
    await api(`sources/${id}/attest`, { note: values.get("note") });
    await library(id);
    notice("已记录人工来源核对。");
  } }, field("核对说明（出处、原文、版本及日期）", node("textarea", { name: "note", rows: "2", required: "" })),
  submit("确认来源已经人工核对"));
  el("source-detail").replaceChildren(section(item.title,
    node("p", { class: "muted" }, [item.publisher, item.version, item.start, item.end].filter(Boolean).join(" · ")),
    publicLink(item.url),
    item.category === "paper" && !session.preview ? node("div", { class: "actions" },
      button("向 Crossref 核对公开 DOI", async () => {
        const result = await api(`sources/${id}/doi`, {});
        await library(id);
        notice(doiStatus[result.status]);
      }),
      item.publication_check ? badge(doiStatus[item.publication_check], item.publication_check === "matched" ? "" : "warn") : null) : null,
    item.replacement_id ? link("查看校订版", "#library/" + item.replacement_id) :
      item.attestation ? node("p", {}, item.attestation) : attest, period,
    node("details", { open: "" }, node("summary", {}, `原文片段（${entries.length}）`), ...entries.map(entry => passageView(entry, false)))));
}

async function projects(id) {
  const list = await api("projects");
  show("project-list", list.map(entry => rowLink("#research/" + entry.id, entry.title, entry.question,
    badge(session.stages[entry.stage]))), empty("暂无研究项目。"));
  if (!id) {
    el("project-detail").replaceChildren();
    return;
  }
  const [entry, sources] = await Promise.all([api("projects/" + id), api("sources")]);
  const stage = select(node("select", { name: "stage" }), session.stages, "仅记日志");
  const source = select(node("select", { name: "source_id", required: "" }),
    Object.fromEntries(sources.map(item => [item.id, item.title + " · " + item.version])), "请选择");
  const choices = { candidate: "候选", include: "纳入", exclude: "排除" };
  const decision = select(node("select", { name: "decision" }), choices);
  const logForm = node("form", { class: "form", submit: async (_form, data) => {
    await api(`projects/${id}/note`, fields(data));
    await projects(id);
  } }, field("研究日志", node("textarea", { name: "note", required: "", rows: "3" })), field("阶段", stage), submit("写入日志"));
  const pick = node("form", { class: "form", submit: async (_form, data) => {
    await api(`projects/${id}/source`, fields(data));
    await projects(id);
  } }, field("知识库来源", source), field("资料决策", decision),
  field("筛选理由", node("input", { name: "note", required: "" })), submit("保存筛选决定"));
  el("project-detail").replaceChildren(section(entry.title, node("p", {}, entry.question),
    node("div", { class: "actions" }, badge(session.stages[entry.stage]), link("新建研究任务", `#compose/research/${id}`),
      link("导出项目记录", `/api/projects/${id}/export`)),
    node("div", { class: "detail-grid" }, logForm, pick),
    node("details", { open: "" }, node("summary", {}, `项目任务（${entry.tasks.length}）`), ...entry.tasks.map(taskRow)),
    node("details", {}, node("summary", {}, `资料清单（${entry.sources.length}）`), ...entry.sources.map(item =>
      rowLink("#library/" + item.id, item.title, item.note, badge(choices[item.decision])))),
    node("details", {}, node("summary", {}, `研究日志（${entry.log.length}）`), node("ul", {},
      ...entry.log.map(item => node("li", {}, `${item.created} · ${item.text}`)))),
    node("details", {}, node("summary", {}, `证据索引（${entry.evidence.length}）`),
      ...entry.evidence.map(item => node("blockquote", {}, `${item.claim_id} · ${item.locator} · ${item.quote}`)))));
}

async function study() {
  const all = el("study-all").checked;
  const [cards, diagnosis, settings] = await Promise.all([api("study/cards" + (all ? "" : "?due=1")), api("study/diagnosis"), api("settings")]);
  select("card-level", settings.study_plan.levels);
  show("card-list", cards.map(card => node("div", { class: "row" }, titleLine(card.question, `${card.level} · 到期 ${card.due}`),
    button("开始练习", () => practice(card)))), empty(all ? "暂无知识卡片。" : "当前没有到期的卡片。"));
  el("diagnosis").replaceChildren(section("掌握诊断", node("p", { class: "muted" },
    `${diagnosis.weak.length} 项待巩固 · ${diagnosis.history.length} 条最近复习记录`),
  node("ul", {}, ...diagnosis.weak.map(item => node("li", {}, `${item.question} · ${item.reason}`)))));
}

function practice(card) {
  const attemptId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random()}`;
  const form = node("form", { class: "form", submit: async (_form, data) => {
    const response = await api(`study/${card.id}/attempt`, { ...fields(data), attempt_id: attemptId });
    const gradeForm = node("form", { class: "form", submit: async (_graded, feedback) => {
      const result = await api(`study/${card.id}/grade`, { ...fields(feedback), attempt_id: response.attempt_id });
      el("practice").replaceChildren(section("练习已记录", node("p", {}, "下次计划日期 · " + result.due)));
      await study();
    } },
    field("对照后的掌握程度", select(node("select", { name: "grade", required: "" }), session.grades, "请选择")),
    field("反馈或错因", node("textarea", { name: "reason", rows: "2", required: "" })),
    submit("保存复习反馈"));
    el("practice").replaceChildren(section("参考答案", node("blockquote", {}, response.reference), gradeForm));
    gradeForm.elements.grade.focus();
  } }, node("p", {}, card.question), field("独立作答", node("textarea", { name: "answer", rows: "4", required: "" })),
  submit("提交并显示参考答案"));
  el("practice").replaceChildren(section("独立练习", form));
  el("practice").scrollIntoView({ block: "nearest" });
  form.elements.answer.focus();
}

function modelConnection() {
  const form = el("model-form");
  const account = form.elements.transport.value === "dsh_account";
  for (const field of ["endpoint", "key_env", "json_schema"]) form.elements[field].disabled = session.preview || account;
  el("dsh-account-hint").hidden = !account;
}

async function settings() {
  const data = await api("settings");
  const form = el("model-form");
  for (const field of ["transport", "endpoint", "name", "embedding", "embedding_endpoint", "key_env", "timeout_seconds"]) form.elements[field].value = data.model[field];
  form.elements.json_schema.checked = data.model.json_schema;
  for (const control of form.elements) control.disabled = session.preview;
  modelConnection();
  el("config-form").elements.config.value = JSON.stringify({ study_plan: data.study_plan, templates: data.templates }, null, 2);
}

async function route() {
  clearTimeout(polling);
  const sequence = ++routeSequence;
  const [value, id, project] = location.hash.slice(1).split("/");
  const view = Object.hasOwn(names, value) ? value : "home";
  for (const name of Object.keys(names)) el("view-" + name).hidden = name !== view;
  const parent = { compose: "tasks", task: "tasks" }[view] || view;
  for (const anchor of document.querySelectorAll("[data-nav]")) {
    if (anchor.dataset.nav === parent) anchor.setAttribute("aria-current", "page");
    else anchor.removeAttribute("aria-current");
  }
  set("breadcrumb", names[view]);
  notice("");
  window.scrollTo(0, 0);
  const routes = {
    home, compose: () => taskForm(id, project), tasks: async () =>
      show("task-list", (await api("tasks")).map(taskRow), empty("暂无任务 · 新建任务", "#compose")),
    task: () => taskDetail(id, sequence), library: () => library(id), research: () => projects(id),
    study: () => { el("practice").replaceChildren(); return study(); }, settings
  };
  await routes[view]();
}

async function start() {
  session = await api("session");
  set("current-date", session.date);
  set("storage-mode", session.preview ? "临时预览资料库" : session.mobile ? "主机上的资料库" : "本地资料库");
  el("mobile-logout").hidden = !session.mobile;
  select("task-kind", { auto: "自动识别", ...session.kinds });
  select("task-method", session.methods, "自动识别");
  select("task-template", session.templates, "自动识别");
  select("search-category", session.categories, "全部类型");
  select("import-category", session.categories);
  el("source-form").elements.category.value = "note";
  el("search-form").elements.date.value = session.date;
  bind(el("task-form"), "submit", async (form, data) => {
    const request = await api("tasks", fields(data, ["historical", "share_remote"]));
    form.reset();
    location.hash = "#task/" + request.id;
  });
  bind(el("search-form"), "submit", async (_form, data) => {
    const results = await api("search", fields(data, ["historical"]));
    el("search-results").replaceChildren(section("检索结果", ...(results.length ? results.map(item => passageView(item)) :
      [empty("没有命中。可调整检索词或适用日期。")])));
  });
  el("starter-button").addEventListener("click", () => safe(async () => {
    const result = await api("sources/starter", {});
    await library(location.hash.split("/")[1]);
    notice(`已载入或确认 ${result.ids.length} 项公开来源。`);
  }));
  bind(el("source-form"), "submit", async (form, formData) => {
    const file = formData.get("file");
    if (!file?.size || file.size > 16 * 1024 * 1024) throw new Error("请选择不超过 16 MiB 的文件。");
    const metadata = fields(formData);
    delete metadata.file;
    if (!metadata.title) metadata.title = file.name;
    const result = file.name.toLowerCase().endsWith(".json") ?
      await api("sources/bundle", JSON.parse(await file.text())) :
      await api("sources/file", { filename: file.name, metadata, base64: await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
        reader.onerror = () => reject(new Error("本机文件读取失败。"));
        reader.readAsDataURL(file);
      }) });
    form.reset();
    form.elements.category.value = "note";
    location.hash = "#library/" + result.id;
    await library(result.id);
    notice("已导入资料。请核对出处与版本。");
  });
  bind(el("project-form"), "submit", async (form, data) => {
    const result = await api("projects", fields(data));
    form.reset();
    location.hash = "#research/" + result.id;
  });
  bind(el("card-form"), "submit", async (form, data) => {
    await api("study/cards", fields(data));
    form.reset();
    await study();
    notice("已保存知识卡片。");
  });
  bind(el("card-import"), "submit", async (form, data) => {
    const file = data.get("file");
    if (!file?.size || file.size > 2_000_000) throw new Error("题库 JSON 须小于 2 MB。");
    const raw = JSON.parse(await file.text());
    const result = await api("study/cards", { cards: Array.isArray(raw) ? raw : raw.cards });
    form.reset();
    await study();
    notice(`已导入 ${result.ids.length} 张卡片。`);
  });
  el("study-all").addEventListener("change", () => safe(study));
  el("model-form").elements.transport.addEventListener("change", modelConnection);
  el("deepseek-preset").addEventListener("click", () => {
    const fields = el("model-form").elements;
    if (fields.endpoint.value.replace(/\/$/, "") !== "https://api.deepseek.com") fields.name.value = "";
    fields.transport.value = "http";
    fields.endpoint.value = "https://api.deepseek.com";
    fields.key_env.value = "LEX_DEEPSEEK_API_KEY";
    fields.json_schema.checked = false;
    modelConnection();
    fields.name.focus();
  });
  bind(el("model-form"), "submit", async (_form, data) => {
    const model = fields(data, ["json_schema"]);
    model.timeout_seconds = Number(model.timeout_seconds);
    await api("settings", { model });
    await settings();
    notice("已保存模型设置。");
  });
  bind(el("config-form"), "submit", async (_form, data) => {
    await api("settings", JSON.parse(data.get("config")));
    await settings();
    notice("已保存配置。现有复习卡片保留创建时的计划。");
  });
  el("index-button").addEventListener("click", () => safe(async () => {
    el("index-button").disabled = true;
    notice("正在建立本机语义索引…");
    try {
      const value = await api("index", {});
      notice(`已新增 ${value.indexed} 个索引片段。`);
    } finally {
      el("index-button").disabled = false;
    }
  }));
  el("download-settings").addEventListener("click", () => safe(async () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(await api("settings"), null, 2)], { type: "application/json" }));
    node("a", { href: url, download: "lex-settings.json" }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }));
  window.addEventListener("hashchange", () => safe(route));
  await route();
}

safe(start);
