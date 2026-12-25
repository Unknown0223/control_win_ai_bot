const PORT = 17865;

async function activeTab() {
  const tabs = await chrome.tabs.query({active: true, lastFocusedWindow: true});
  return tabs[0] || null;
}

async function run(job) {
  if (job.action === "open") {
    const tab = await activeTab();
    if (!tab) return {ok: false, error: "no tab"};
    await chrome.tabs.update(tab.id, {url: job.payload.url});
    return {ok: true, url: job.payload.url};
  }
  const tab = await activeTab();
  if (!tab || !tab.id) return {ok: false, error: "no tab"};
  try {
    return await chrome.tabs.sendMessage(tab.id, job);
  } catch (_error) {
    await chrome.scripting.executeScript({target: {tabId: tab.id}, files: ["page.js"]});
    return await chrome.tabs.sendMessage(tab.id, job);
  }
}

async function loop() {
  try {
    const focused = await chrome.windows.getLastFocused();
    if (!focused || !focused.focused) {
      setTimeout(loop, 400);
      return;
    }
    const response = await fetch(`http://127.0.0.1:${PORT}/next`);
    const job = await response.json();
    if (job && job.id && job.action && job.action !== "idle") {
      let data = {ok: false, error: "failed"};
      try {
        data = await run(job) || data;
      } catch (error) {
        data = {ok: false, error: String(error)};
      }
      await fetch(`http://127.0.0.1:${PORT}/result`, {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({id: job.id, ok: Boolean(data.ok), data, error: data.error || ""})
      });
    }
  } catch (_error) {
    // Dastur yopiq bo'lsa keyinroq qayta ulanadi.
  }
  setTimeout(loop, 250);
}

loop();
chrome.alarms.create("control-win", {periodInMinutes: 1});
chrome.alarms.onAlarm.addListener(() => loop());
