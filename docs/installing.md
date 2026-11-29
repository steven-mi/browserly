# Installing Browserly

Browserly has three parts: a Chrome extension, a native-messaging host, and a Python SDK. Installing means
registering the host with your browser, loading the extension once, and making the SDK importable.

Requirements: macOS or Linux, Chrome/Chromium/Brave/Edge, Python 3.9+. The host uses only the standard library.
(Windows is not supported by the installer yet.)

## 1. Get the code and the SDK

```bash
git clone https://github.com/steven-mi/browserly.git && cd browserly
pip install -e .            # or: export PYTHONPATH=$PWD/python
```

## 2. Register the native host

```bash
python3 scripts/install.py                 # every detected Chromium browser
python3 scripts/install.py --browser chrome   # just one (chrome, chromium, brave, edge)
```

This writes:

- `~/.browserly/browserly-host`: a tiny launcher that pins the Python interpreter you ran the script with. Chrome starts
  hosts with a minimal environment, so it cannot rely on `PATH`.
- `com.browserly.host.json` in the browser's `NativeMessagingHosts` folder. It allows exactly one extension origin.

## 3. Load the extension (once)

Chrome cannot be scripted to do this, so it is manual:

1. Open `chrome://extensions` and enable **Developer mode**.
2. Click **Load unpacked** and select the repository's `extension/` folder
   (in the macOS file picker: `Cmd+Shift+G`, paste the path).
3. The options page opens. Click **Grant all sites**, or enter specific origins such as `https://example.com/*`.
   Until you do, the extension can list and open tabs but cannot read or act on pages.
4. Optional: tick **Allow running JavaScript in pages** to enable `page.evaluate()` / `wait_for_function()`.

The extension ID is fixed by the `key` in `extension/manifest.json`: `kolnbghimjimjdckimcjklcpohocbajd`. The card on
`chrome://extensions` should show that ID. If it differs, run `python3 scripts/install.py --extension-id <id>`.

## 4. Check it

```bash
python3 -c "from browserly import Browser; print(Browser.connect().status())"
```

You should see `extensionConnected: True`. Then try `examples/basic.py`.

## Updating

```bash
python3 scripts/update.py            # refresh host + reload the extension
python3 scripts/update.py --pull     # git pull --ff-only first
```

`update.py` re-runs the installer, then asks the running extension to reload itself (which also restarts the host on the
new code) and waits for it to come back. If the browser isn't connected it tells you to click the reload icon on
`chrome://extensions`. A browser still running a build from before the reload command existed needs that manual
reload once.

## Uninstalling

```bash
python3 scripts/install.py --uninstall      # removes the host manifest(s)
```

Then remove the extension on `chrome://extensions` and, if you like, delete `~/.browserly/`.

## Troubleshooting

| Symptom | Check |
|---|---|
| `BrowserUnavailableError: Cannot reach the Browserly host` | Chrome isn't running, the extension isn't loaded/enabled, or the host isn't registered. `~/.browserly/host.log` not existing means Chrome never started the host. |
| In the service-worker console: "Access to the specified native messaging host is forbidden" | The extension ID differs from the one allowed in the host manifest (step 3). |
| "Specified native messaging host not found" | The manifest is missing from this browser's `NativeMessagingHosts` folder (or a different profile/browser). Re-run `install.py`. |
| "Native host has exited" | The launcher failed to start: its Python path no longer exists. Re-run `install.py`. |
| `PermissionDeniedError` on a page | Grant that site on the options page. Browser-internal pages (`chrome://`, Web Store) can never be scripted. |
| `PermissionDeniedError: "evaluate" permission is disabled` | Intended default. Enable it on the options page. |
| Cloudflare or bot checks | Use your normal, established browser profile. Fresh automated profiles are challenged, and Browserly does not try to evade checks. |

The extension's service-worker console is reachable via the **service worker** link on its `chrome://extensions` card.
The host logs to `~/.browserly/host.log` (set `BROWSERLY_DEBUG=1` for detail).
