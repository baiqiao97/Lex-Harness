import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

async function complete(runtime) {
  const find = createRequire(join(runtime, "package.json"));
  const manifest = find("@deepseek-ai/dsh/package.json");
  if (manifest.version !== "0.2.3-alpha.4") return { error: "HOST_VERSION" };
  const load = name => import(pathToFileURL(find.resolve("@deepseek-ai/" + name)).href);
  const { Context } = await load("cordis");
  const input = JSON.parse(readFileSync(0, "utf8"));
  const context = new Context();
  try {
    await context.plugin((await load("dsh-credentials-local")).default, { watch: false });
    await context.plugin((await load("dsh-authorization")).default);
    await context.plugin((await load("dsh-deepseek-account")).default);
    await context.plugin((await load("dsh-deepseek-auth")).default);
    await context.plugin((await load("dsh-llm")).LlmRuntime);
    await context.plugin(await load("dsh-llm-deepseek-account"), {
      baseURL: "https://api.deepseek.com/anthropic", modelsMaxAgeMs: 0,
    });

    let text = "";
    for await (const chunk of context.llm.stream({
      provider: "deepseek-account", model: input.model, system: input.system,
      messages: [{ role: "user", content: [{ type: "text", text: input.content }] }],
      maxTokens: 2500, reasoningEffort: "off", temperature: 0.1,
    })) {
      if (chunk.type === "text-delta") text += chunk.text;
      if (text.length > 500_000) return { error: "OUTPUT_LIMIT" };
      if (chunk.type === "finish") {
        if (chunk.reason.kind === "stop") return { text };
        return { error: chunk.reason.failure?.code ?? (chunk.reason.kind === "max-tokens" ? "OUTPUT_LIMIT" : "MODEL_FAILED") };
      }
    }
    return { error: "MODEL_FAILED" };
  } finally {
    await context.fiber.dispose();
  }
}

try {
  process.stdout.write(JSON.stringify(await complete(process.argv[2])) + "\n");
} catch {
  process.stdout.write('{"error":"HOST_STARTUP"}\n');
}
