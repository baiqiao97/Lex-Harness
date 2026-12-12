import { pathToFileURL } from "node:url";

const { LlmAdapter } = await import(pathToFileURL(process.env.LEX_TEST_DSH_LLM).href);
export const name = "lex-test-transport";
export const inject = ["llm"];

class TestTransport extends LlmAdapter {
  async resolveModel(provider, model) {
    return { provider, id: model, name: model,
      reasoning: { efforts: [{ id: "off", name: "Off" }], defaultEffort: "off" } };
  }

  async *stream(options) {
    const results = options.messages.filter(message => message.role === "tool");
    if (!results.length) {
      const tools = options.tools?.map(item => item.name) || [];
      if (tools.length !== 5 || tools.some(name => !name.startsWith("lex_"))) {
        throw new Error("Agent exposes tools outside its Lex scope: " + tools.join(","));
      }
      yield* this.call("lex-search-smoke", "lex_search", { query: "诚信原则", date: "2026-12-09" });
      return;
    }
    if (results.length === 1) {
      const result = JSON.parse(results[0].content.find(part => part.type === "text").text);
      const [item] = result.items;
      if (result.scope !== "explicit_source_ids" || !item || item.locator !== "第七条") throw new Error("Search output incorrect");
      yield* this.call("lex-check-smoke", "lex_check_citation", { date: "2026-12-09", citation: {
        passage_id: item.id, identifier: item.identifier, version: item.version, locator: item.locator, quote: item.text,
      } });
      return;
    }
    if (results.length === 2) {
      const result = JSON.parse(results[1].content.find(part => part.type === "text").text);
      if (result.status !== "matched" || result.scope !== "citation_only") throw new Error("Citation check incorrect");
      yield* this.call("lex-reject-smoke", "lex_check_citation", { date: "2026-12-09", citation: {
        passage_id: "missing", identifier: "中华人民共和国民法典", version: "2020", locator: "第九千条", quote: "这是不存在的引用内容。",
      } });
      return;
    }
    const parse = (index) => JSON.parse(results[index].content.find(part => part.type === "text").text);
    if (results.length === 3) {
      const failed = parse(2);
      if (failed.status !== "unverified" || failed.issues[0] !== "source_missing") throw new Error("False citation accepted");
      yield* this.call("lex-start-smoke", "lex_start_task", {
        question: "诚信原则", date: "2026-12-09", kind: "reason",
      });
      return;
    }
    if (results.length === 4) {
      const task = parse(3);
      if (task.state !== "unverified" || task.evidence[0]?.locator !== "第七条") throw new Error("Task context incorrect");
      yield* this.call("lex-draft-smoke", "lex_submit_draft", { task_id: task.task_id,
        draft: { claims: [], counterarguments: [], assumptions: [], open_questions: [] },
      });
      return;
    }
    if (results.length === 5) {
      const task = parse(4);
      if (!task.issues.some(issue => issue.code === "empty_draft")) throw new Error("Audit did not block empty draft");
      yield* this.call("lex-resume-smoke", "lex_resume_task", { task_id: task.task_id });
      return;
    }
    if (results.length === 6) {
      const resumed = parse(5);
      if (resumed.task_id !== parse(3).task_id || resumed.state !== "unverified") throw new Error("Task was not persisted");
      yield* this.call("lex-guard-smoke", "read", { file_path: "guard-fixture.txt" });
      return;
    }
    const guard = results[6].content.find(part => part.type === "text").text;
    if (!guard.match(/仅允许 Lex 法学工具|unknown tool|not found/i) || guard.includes("LEX_GUARD_FIXTURE_PRIVATE")) throw new Error("Lex-only guard incorrect");
    const text = "LEX_DSH_ROUND_TRIP_OK";
    yield { type: "block-start", index: 0, blockType: "text" };
    yield { type: "text-delta", index: 0, text };
    yield { type: "block-end", index: 0, block: { type: "text", text } };
    yield { type: "finish", reason: { kind: "stop" } };
  }

  async *call(id, name, parameters) {
    const args = JSON.stringify(parameters);
    yield { type: "block-start", index: 0, blockType: "tool-call" };
    yield { type: "tool-call-delta", index: 0, id, name, argumentsDelta: args };
    yield { type: "block-end", index: 0, block: { type: "tool-call", id, name, arguments: args } };
    yield { type: "finish", reason: { kind: "tool-calls" } };
  }
}

export function apply(ctx) {
  ctx.llm.registerAdapter(["lex-transport"], new TestTransport());
}
