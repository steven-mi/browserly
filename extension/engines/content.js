// HumanBrowser page engine: command dispatcher. Must be injected last.
(() => {
  const hb = window.__hb;
  if (!hb || hb.ready) return;

  hb.run = async (command, args) => {
    try {
      const fn = hb.commands[command];
      if (!fn) throw new hb.HBError("UNKNOWN_COMMAND", `Unknown page command: ${command}`);
      const result = await fn(args || {});
      return { ok: true, result: result === undefined ? null : result };
    } catch (e) {
      return { ok: false, error: { code: e.code || "EXECUTION_ERROR", message: String((e && e.message) || e) } };
    }
  };
  hb.ready = true;
})();
