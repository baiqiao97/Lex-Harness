import { spawn } from "node:child_process";

export const name = "lex-harness";
export const inject = ["tools"];

const string = { type: "string" };
const object = (properties, required) => ({ type: "object", properties, required, additionalProperties: false });

function bridge(payload, signal) {
  signal.throwIfAborted();
  return new Promise((resolve, reject) => {
    const env = { ...process.env, PYTHONUTF8: "1" };
    const child = spawn(env.LEX_PYTHON || "python", ["-m", "lex_harness", "dsh-bridge"], {
      env, shell: false, windowsHide: true, stdio: ["pipe", "pipe", "pipe"], signal,
    });
    const chunks = [];
    let size = 0;
    let failure;
    const timeout = setTimeout(() => {
      failure = new Error("Lex Harness 本地桥接超时。");
      child.kill();
    }, 12000);
    child.on("error", (error) => { failure = error; });
    child.stderr.resume();
    child.stdout.on("data", (chunk) => {
      size += chunk.length;
      if (size > 512000) {
        failure = new Error("Lex Harness 桥接输出超过大小上限。");
        child.kill();
      } else chunks.push(chunk);
    });
    child.stdin.on("error", () => {});
    child.on("close", (code) => {
      clearTimeout(timeout);
      if (signal.aborted) return reject(signal.reason);
      if (failure) return reject(failure);
      if (code !== 0) return reject(new Error("Lex Harness 本地桥接失败，请检查 Python 安装和允许的来源。"));
      try { resolve(JSON.parse(Buffer.concat(chunks).toString("utf8"))); }
      catch { reject(new Error("Lex Harness 本地桥接返回了无效数据。")); }
    });
    child.stdin.end(JSON.stringify(payload), "utf8");
  });
}

function tool(name, description, parameters, outputSchema, action) {
  return { name, description, parameters,
    output: { schema: outputSchema, render: (_args, value) => [{ type: "text", text: JSON.stringify(value) }] },
    async execute(args, execution) {
      return bridge({ ...args, action }, execution.signal);
    }
  };
}

const anyObject = { type: "object", additionalProperties: true };
const taskOutput = object({ task_id: string, state: string, sections: anyObject,
  evidence: { type: "array", items: anyObject }, issues: { type: "array", items: anyObject }, plan: anyObject },
  ["task_id", "state", "sections", "evidence", "issues", "plan"]);

export function apply(ctx) {
  const taskTools = Boolean(process.env.LEX_DSH_TASK_SCOPE);
  if (process.env.LEX_DSH_LEGAL_ONLY === "1") {
    const names = ["lex_search", "lex_check_citation"];
    if (taskTools) names.push("lex_start_task", "lex_resume_task", "lex_submit_draft");
    const allowed = new Set(names);
    ctx.on("agent/created", ({ agent }) => {
      agent.ctx.tools.restrict({ allow: names });
    });
    ctx.tools.guard((execution) => allowed.has(execution.name) ? undefined : "此 DSH 工作区仅允许 Lex 法学工具。");
  }
  ctx.tools.register(tool("lex_search",
    "检索由用户明确允许的 Lex Harness 本地资料，返回出处、适用日期状态及原文。date 只传用户指定的适用日期，未指定时省略。limit 可限制返回条数（1 至 6）。引文需要另行核对。",
    object({ query: string, date: string, limit: { type: "integer", minimum: 1, maximum: 6 } }, ["query"]),
    object({ scope: string, items: { type: "array", items: object({
      id: string, title: string, identifier: string, version: string, locator: string, text: string,
      date_state: string, url: string, category: string,
    }, ["id", "title", "identifier", "version", "locator", "text", "date_state", "url", "category"]) } }, ["scope", "items"]),
    "search"));
  ctx.tools.register(tool("lex_check_citation",
    "对照已授权 Lex 来源独立核对引文、标识、条号和日期。匹配结果仅证明引文一致性，结论与资料支持程度需人工复核。",
    object({ date: string, citation: object({
      passage_id: string, identifier: string, version: string, locator: string, quote: string,
    }, ["passage_id", "identifier", "version", "locator", "quote"]) }, ["citation"]),
    object({ status: string, issues: { type: "array", items: string }, date: string, scope: string,
      passage_hash: string }, ["status", "issues"]), "verify"));
  if (taskTools) {
    ctx.tools.register(tool("lex_start_task",
      "为法学任务建立持久化记录，并从明确授权的资料中收集证据。最终审核在 Lex 工作台执行。",
      object({ question: string, kind: string, date: string }, ["question"]), taskOutput, "start_task"));
    ctx.tools.register(tool("lex_resume_task",
      "读取或恢复由同一个 DSH 工作区创建的 Lex 任务并返回当前核验状态。",
      object({ task_id: string }, ["task_id"]), taskOutput, "read_task"));
    ctx.tools.register(tool("lex_submit_draft",
      "提交结构化草稿并运行独立程序核验。草稿含 claims、counterarguments、assumptions 和 open_questions，仍需人工检查实质支持。",
      object({ task_id: string, draft: anyObject }, ["task_id", "draft"]), taskOutput, "draft_task"));
  }
}
