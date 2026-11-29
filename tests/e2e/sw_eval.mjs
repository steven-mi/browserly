// Evaluate an expression inside the HumanBrowser extension's service worker (test helper).
//   node sw_eval.mjs <debug-port> "<expression>"
const [port, expression] = process.argv.slice(2);
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const sw = targets.find((t) => t.type === "service_worker" && t.url.endsWith("/background.js"));
if (!sw) {
  console.error("service worker target not found: " + JSON.stringify(targets.map((t) => [t.type, t.url])));
  process.exit(2);
}
const ws = new WebSocket(sw.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r));
ws.send(JSON.stringify({ id: 1, method: "Runtime.evaluate", params: { expression, awaitPromise: true, returnByValue: true } }));
ws.addEventListener("message", (m) => {
  const msg = JSON.parse(m.data);
  if (msg.id !== 1) return;
  if (msg.result?.exceptionDetails) {
    console.error(msg.result.exceptionDetails.exception?.description || msg.result.exceptionDetails.text);
    process.exit(1);
  }
  console.log(JSON.stringify(msg.result.result.value ?? null));
  process.exit(0);
});
setTimeout(() => process.exit(3), 15000);
