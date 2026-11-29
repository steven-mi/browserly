// HumanBrowser service worker: owns the native-messaging port to the local host process.
import { PROTOCOL_VERSION, handleCommand, setEmitter, supportedCommands } from "./router.js";

const HOST_NAME = "com.humanbrowser.host";
let port = null;
let retryDelay = 1000;

const send = (msg) => {
  if (!port) return false;
  try {
    port.postMessage(msg);
    return true;
  } catch (e) {
    console.warn("[humanbrowser] send failed", e);
    return false;
  }
};

setEmitter((event, tabId, data) => send({ protocolVersion: PROTOCOL_VERSION, event, tabId, data }));

const onMessage = async (msg) => {
  if (!msg || typeof msg.id !== "string" || typeof msg.command !== "string") return;
  send(await handleCommand(msg));
};

const connect = () => {
  if (port) return;
  try {
    port = chrome.runtime.connectNative(HOST_NAME);
  } catch (e) {
    console.warn("[humanbrowser] connectNative failed", e);
    port = null;
    return;
  }
  port.onMessage.addListener(onMessage);
  port.onDisconnect.addListener(() => {
    const err = chrome.runtime.lastError;
    if (err) console.warn("[humanbrowser] native host disconnected:", err.message);
    port = null;
    // Back off; the alarm below also retries so a sleeping service worker is revived.
    setTimeout(connect, retryDelay);
    retryDelay = Math.min(retryDelay * 2, 30000);
  });
  send({
    protocolVersion: PROTOCOL_VERSION,
    event: "extension.ready",
    data: {
      extensionVersion: chrome.runtime.getManifest().version,
      commands: supportedCommands(),
      userAgent: navigator.userAgent,
    },
  });
  retryDelay = 1000;
};

chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener((details) => {
  connect();
  if (details.reason === "install") chrome.runtime.openOptionsPage();
});
chrome.alarms.create("hb-keepalive", { periodInMinutes: 1 });
chrome.alarms.onAlarm.addListener(connect);

connect();
