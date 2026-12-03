/**
 * My Coding Harness - JavaScript starter (Phase 0)
 * =================================================
 *
 * This file makes ONE call to an LLM and prints the answer. That's all.
 * Your job over the day is to grow it into a full coding agent.
 *
 * Run it (Node.js 18 or newer - it has fetch built in):
 *     node index.js
 *
 * Before running, set three environment variables (or put them in a .env file
 * in the folder you run from - see .env.example in the repo root):
 *     LLM_BASE_URL   e.g. https://api.groq.com/openai/v1
 *     LLM_API_KEY    your key from the provider's website
 *     LLM_MODEL      a model name from the provider, e.g. openai/gpt-oss-120b
 *
 * No npm packages are needed. (You may use the `openai` package later if you
 * prefer - but doing it by hand first teaches you what it hides.)
 *
 * This file uses CommonJS (require). If you prefer ES modules (import), rename it
 * to index.mjs and update harness.json.
 */

const fs = require("fs");
const path = require("path");

/**
 * Tiny .env loader: reads KEY=VALUE lines into process.env.
 *
 * IMPORTANT: it never overwrites a variable that is already set. The test
 * runner sets LLM_BASE_URL etc. to point at a fake server, and your .env
 * must not override that.
 */
function loadDotenv(file) {
  if (!fs.existsSync(file)) return;
  for (let line of fs.readFileSync(file, "utf8").split(/\r?\n/)) {
    line = line.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const i = line.indexOf("=");
    const key = line.slice(0, i).trim();
    const value = line.slice(i + 1).trim().replace(/^["']|["']$/g, "");
    if (process.env[key] === undefined) process.env[key] = value;
  }
}

/**
 * Send a Chat Completions request and return the parsed JSON response.
 *
 * The request is a plain HTTP POST:
 *     URL:     <baseUrl>/chat/completions
 *     Headers: Content-Type: application/json
 *              Authorization: Bearer <apiKey>
 *     Body:    {"model": "...", "messages": [ {"role": "user", "content": "..."} ]}
 */
async function callLLM(baseUrl, apiKey, model, messages) {
  const url = baseUrl.replace(/\/+$/, "") + "/chat/completions";
  const body = {
    model: model,
    messages: messages,
  };

  // fetch throws (rejects) when the server can't be reached.
  // TODO(phase 0): catch that and print a friendly message instead of a crash.
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + apiKey,
    },
    body: JSON.stringify(body), // JS object -> JSON text
  });

  // Unlike Python's urllib, fetch does NOT throw on 4xx/5xx responses.
  // TODO(phase 0): check response.ok / response.status and handle errors (401, 429, ...).

  return await response.json(); // JSON text -> JS object
}

async function main() {
  // Look for .env in the current folder, then in the folder above this file
  // (the repo root), so it is found even when you run the harness elsewhere.
  loadDotenv(".env");
  loadDotenv(path.join(__dirname, "..", ".env"));
  const baseUrl = process.env.LLM_BASE_URL || "";
  const apiKey = process.env.LLM_API_KEY || "";
  const model = process.env.LLM_MODEL || "";

  if (!baseUrl || !model) {
    console.error("Error: please set LLM_BASE_URL and LLM_MODEL (see .env.example).");
    return 1;
  }

  // TODO(phase 0): read the prompt from the command line:  node index.js -p "your prompt"
  //                (look at process.argv)
  const prompt = "Say hello in one short sentence.";

  // A conversation is just a list of messages. Each has a role and some content.
  const messages = [{ role: "user", content: prompt }];

  const data = await callLLM(baseUrl, apiKey, model, messages);

  // The response looks like:
  // {
  //   "choices": [ { "message": { "role": "assistant", "content": "Hello!" }, "finish_reason": "stop" } ],
  //   "usage":   { "prompt_tokens": 12, "completion_tokens": 3, "total_tokens": 15 }
  // }
  const reply = data.choices[0].message.content;
  console.log(reply);

  // TODO(phase 0): print the token usage (data.usage) to stderr with console.error,
  //                so it does not mix with the answer on stdout.
  return 0;
}

main().then((code) => {
  process.exitCode = code; // (process.exit() can cut off output that is still being written)
});
