// Browserly page engine: command dispatcher. Must be injected last.
(() => {
  const bl = window.__browserly;
  if (!bl || bl.ready) return;

  bl.run = async (command, args) => {
    try {
      const fn = bl.commands[command];
      if (!fn) throw new bl.BrowserlyError("UNKNOWN_COMMAND", `Unknown page command: ${command}`);
      const result = await fn(args || {});
      return { ok: true, result: result === undefined ? null : result };
    } catch (e) {
      return { ok: false, error: { code: e.code || "EXECUTION_ERROR", message: String((e && e.message) || e) } };
    }
  };
  bl.ready = true;
})();
