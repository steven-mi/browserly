const $ = (id) => document.getElementById(id);
const say = (t) => {
  $("status").textContent = t;
};

const refresh = async () => {
  const { origins = [] } = await chrome.permissions.getAll();
  const list = $("granted");
  list.replaceChildren();
  if (!origins.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "None. The extension cannot read or control any page yet.";
    list.append(li);
  }
  for (const o of origins) {
    const li = document.createElement("li");
    li.textContent = o;
    list.append(li);
  }
  const { permissions = {} } = await chrome.storage.local.get("permissions");
  $("evaluate").checked = !!permissions.evaluate;
};

// permissions.request must be called directly from a user gesture.
$("grant").addEventListener("click", async () => {
  const origins = $("origins").value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!origins.length) return say("Enter at least one origin pattern.");
  try {
    const ok = await chrome.permissions.request({ origins });
    say(ok ? "Access granted." : "Request declined.");
  } catch (e) {
    say("Invalid pattern: " + e.message);
  }
  refresh();
});
$("grant-all").addEventListener("click", async () => {
  const ok = await chrome.permissions.request({ origins: ["<all_urls>"] });
  say(ok ? "Access to all sites granted." : "Request declined.");
  refresh();
});
$("revoke-all").addEventListener("click", async () => {
  const { origins = [] } = await chrome.permissions.getAll();
  if (origins.length) await chrome.permissions.remove({ origins });
  say("Site access revoked.");
  refresh();
});
$("evaluate").addEventListener("change", async (e) => {
  const { permissions = {} } = await chrome.storage.local.get("permissions");
  await chrome.storage.local.set({ permissions: { ...permissions, evaluate: e.target.checked } });
  say(e.target.checked ? "JavaScript evaluation enabled." : "JavaScript evaluation disabled.");
});

refresh();
