import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const resolve = createRequire(join(process.argv[2], "package.json")).resolve;
const load = name => import(pathToFileURL(resolve("@deepseek-ai/" + name)).href);
const { Context } = await load("cordis");
const { credentialKey } = await load("dsh-credentials");
const context = new Context();
await context.plugin((await load("dsh-credentials-local")).default, { watch: false });
const token = "lex-local-synthetic-account-test";
await context.credentials.modifyRecord(credentialKey("deepseek-account-platform", "default"), () => ({
  kind: "grant", payload: { version: 1, token, issuer: "https://platform.deepseek.com" },
}));
await context.fiber.dispose();

globalThis.fetch = async (address, options) => {
  const url = new URL(address);
  assert.equal(url.origin, "https://api.deepseek.com");
  const headers = new Headers(options?.headers);
  assert.equal(headers.get("x-dsh-auth-token"), token);
  assert.equal(headers.get("authorization"), null);
  if (url.pathname === "/models") {
    return Response.json({ data: [{ id: "deepseek-flash", output_modalities: ["text"],
                                   api_capabilities: { anthropic_messages: {} } }] });
  }
  assert.equal(url.pathname, "/anthropic/v1/messages");
  const request = JSON.parse(options.body);
  assert.equal(request.model, "deepseek-flash");
  assert(!request.tools?.length);
  const packets = [
    { type: "message_start", message: { id: "msg_fixture", type: "message", role: "assistant", model: request.model,
      content: [], stop_reason: null, stop_sequence: null, usage: { input_tokens: 4, output_tokens: 0 } } },
    { type: "content_block_start", index: 0, content_block: { type: "text", text: "" } },
    { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: '{"claims":[],"open_questions":[]}' } },
    { type: "content_block_stop", index: 0 },
    { type: "message_delta", delta: { stop_reason: "end_turn", stop_sequence: null }, usage: { output_tokens: 8 } },
    { type: "message_stop" },
  ];
  return new Response(packets.map(packet => `event: ${packet.type}\ndata: ${JSON.stringify(packet)}\n\n`).join(""),
                      { headers: { "Content-Type": "text/event-stream" } });
};
