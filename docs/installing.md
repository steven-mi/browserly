# Installing Browserly

Browserly has three parts: a Chrome extension, a native-messaging host, and a Python SDK. One package contains all
three, and the `browserly` command wires them together.

Requirements: macOS or Linux, Chrome/Chromium/Brave/Edge, Python 3.9+. The host uses only the standard library.
(Windows is not supported by the installer yet.)

## 1. Install the package

```bash
pip install browserly-py        # the distribution is browserly-py; you import `browserly`
```

Use the Python environment your scripts run in. To get the command only, `pipx install browserly-py` works too, and you
can then `pip install browserly-py` in a project to import the SDK.

Not on PyPI yet? Install the current code from GitHub instead:

```bash
pip install git+https://github.com/steven-mi/browserly.git
```

From a clone, for development: `pip install -e .`. The extension then loads straight from the clone's `extension/`
folder, so edits take effect after a reload (see [Updating](#updating)).

## 2. Register the native host

```bash
browserly install                  # every detected Chromium browser
browserly install --browser chrome # just one (chrome, chromium, brave, edge)
```

This writes:

- `~/.browserly/browserly-host`: a tiny launcher that pins the Python interpreter you ran the command with. Chrome
  starts hosts with a minimal environment, so it cannot rely on `PATH`.
- `com.browserly.host.json` in each browser's `NativeMessagingHosts` folder. It allows exactly one extension origin.
- `~/.browserly/extension/`: a copy of the extension (pip installs only; a clone is loaded in place). The path stays the
  same across upgrades and virtualenv changes.

The command prints the folder to load in the next step.

## 3. Load the extension (once)

Chrome cannot be scripted to do this, so it is manual:

1. Open `chrome://extensions` and enable **Developer mode**.
2. Click **Load unpacked** and select the folder `browserly install` printed
   (in the macOS file picker: `Cmd+Shift+G`, paste the path).
3. The options page opens. Click **Grant all sites**, or enter specific origins such as `https://example.com/*`.
   Until you do, the extension can list and open tabs but cannot read or act on pages.
4. Optional: turn on **Allow running JavaScript in pages** to enable `page.evaluate()` / `wait_for_function()`.

The extension ID is fixed by the `key` in `extension/manifest.json`: `kolnbghimjimjdckimcjklcpohocbajd`. The card on
`chrome://extensions` should show that ID. If it differs, run `browserly install --extension-id <id>`.

## 4. Check it

```bash
browserly doctor
```

It checks the launcher, the manifest in each browser, the extension files and the live connection, and tells you which
step to repeat if one fails. Then try `examples/basic.py`, or:

```bash
python3 -c "from browserly import Browser; print(Browser.connect().status())"   # extensionConnected: True
```

## Updating

```bash
pip install -U browserly-py
browserly update
```

`browserly update` re-runs the installer (refreshing the launcher, the manifests and the extension copy), then asks the
running extension to reload itself, which also restarts the host on the new code, and waits for it to come back. If the
browser isn't connected it tells you to click the reload icon on `chrome://extensions`. A browser still running a build
from before the reload command existed needs that manual reload once.

In a clone: `browserly update --pull` runs `git pull --ff-only` first.

## Uninstalling

```bash
browserly uninstall
pip uninstall browserly-py
```

`uninstall` removes the host manifests, the launcher and the copied extension. Then remove the extension on
`chrome://extensions` and, if you like, delete `~/.browserly/` (settings and logs).

## Troubleshooting

Start with `browserly doctor`.

| Symptom | Check |
|---|---|
| `BrowserUnavailableError: Cannot reach the Browserly host` | Chrome isn't running, the extension isn't loaded/enabled, or the host isn't registered. `~/.browserly/host.log` not existing means Chrome never started the host. |
| In the service-worker console: "Access to the specified native messaging host is forbidden" | The extension ID differs from the one allowed in the host manifest (step 3). |
| "Specified native messaging host not found" | The manifest is missing from this browser's `NativeMessagingHosts` folder (or a different profile/browser). Re-run `browserly install`. |
| "Native host has exited" | The launcher failed to start: the Python it points to was removed (a deleted virtualenv, an uninstalled package). Run `browserly install` from the environment you want to use. |
| `PermissionDeniedError` on a page | Grant that site on the options page. Browser-internal pages (`chrome://`, Web Store) can never be scripted. |
| `PermissionDeniedError: "evaluate" permission is disabled` | Intended default. Enable it on the options page. |
| Cloudflare or bot checks | Use your normal, established browser profile. Fresh automated profiles are challenged, and Browserly does not try to evade checks. |

The extension's service-worker console is reachable via the **service worker** link on its `chrome://extensions` card.
The host logs to `~/.browserly/host.log` (set `BROWSERLY_DEBUG=1` for detail).

Don't use `uvx browserly-py install`: the launcher would point at a temporary environment that uv may delete. Install
the package into a real environment first.
