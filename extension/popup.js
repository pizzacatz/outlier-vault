const healthBadge = document.getElementById("healthBadge");
const singleView = document.getElementById("singleView");
const batchView = document.getElementById("batchView");
const statusBox = document.getElementById("statusBox");

const authorInput = document.getElementById("authorInput");
const textInput = document.getElementById("textInput");
const notesInput = document.getElementById("notesInput");
const analyzeCheckbox = document.getElementById("analyzeCheckbox");
const saveBtn = document.getElementById("saveBtn");

const batchSummary = document.getElementById("batchSummary");
const batchAnalyzeCheckbox = document.getElementById("batchAnalyzeCheckbox");
const scrollRescanBtn = document.getElementById("scrollRescanBtn");
const importBatchBtn = document.getElementById("importBatchBtn");

let extractedData = null;

function setStatus(msg) {
  statusBox.textContent = msg;
  statusBox.classList.remove("hidden");
}

async function getActiveTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function extractFromTab(tabId) {
  const results = await chrome.scripting.executeScript({
    target: { tabId },
    files: ["content.js"],
  });
  return results?.[0]?.result || null;
}

function renderExtracted(data) {
  extractedData = data;
  if (!data) {
    setStatus("Could not extract content from this page.");
    return;
  }

  if (data.mode === "linkedin_saved_posts") {
    singleView.classList.add("hidden");
    batchView.classList.remove("hidden");
    batchSummary.textContent = `Found ${data.items.length} visible saved post(s) on this page.`;
    importBatchBtn.disabled = data.items.length === 0;
  } else {
    batchView.classList.add("hidden");
    singleView.classList.remove("hidden");
    authorInput.value = data.item.author || "";
    textInput.value = data.item.text || "";
  }
}

async function init() {
  chrome.runtime.sendMessage({ type: "HEALTH" }, (res) => {
    if (res?.ok) {
      healthBadge.textContent = "connected";
      healthBadge.classList.add("ok");
    } else {
      healthBadge.textContent = "offline";
      healthBadge.classList.add("err");
      setStatus(res?.error || "Clipper server offline. Run `outlier-vault serve` in your terminal.");
    }
  });

  try {
    const tab = await getActiveTab();
    if (!tab?.id) return;
    const data = await extractFromTab(tab.id);
    renderExtracted(data);
  } catch (err) {
    setStatus(`Extraction error: ${err.message}`);
  }
}

saveBtn.addEventListener("click", () => {
  if (!extractedData?.item) return;
  saveBtn.disabled = true;
  setStatus("Saving clip...");

  const payload = {
    ...extractedData.item,
    author: authorInput.value.trim() || extractedData.item.author,
    text: textInput.value.trim(),
    notes: notesInput.value.trim(),
    analyze: analyzeCheckbox.checked,
  };

  chrome.runtime.sendMessage({ type: "SAVE_CLIP", payload }, (res) => {
    saveBtn.disabled = false;
    if (!res?.ok) {
      setStatus(`Error: ${res?.error || "Failed to save clip"}`);
      return;
    }
    if (res.duplicate) {
      setStatus(`Already saved earlier:\n${res.file}`);
    } else {
      const analyzedText = res.analyzed ? " (analyzed with Gemini)" : " (saved un-analyzed)";
      setStatus(`Saved${analyzedText}:\n${res.filename || res.file}`);
    }
  });
});

scrollRescanBtn.addEventListener("click", async () => {
  scrollRescanBtn.disabled = true;
  setStatus("Scrolling LinkedIn Saved Posts to load more...");
  try {
    const tab = await getActiveTab();
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: () => {
        window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" });
      },
    });
    await new Promise((r) => setTimeout(r, 1500));
    const data = await extractFromTab(tab.id);
    renderExtracted(data);
    setStatus(`Rescanned: ${data?.items?.length || 0} saved post(s) currently loaded.`);
  } catch (err) {
    setStatus(`Scroll error: ${err.message}`);
  } finally {
    scrollRescanBtn.disabled = false;
  }
});

importBatchBtn.addEventListener("click", () => {
  if (!extractedData?.items?.length) return;
  importBatchBtn.disabled = true;
  setStatus(`Importing ${extractedData.items.length} saved post(s)...`);

  const payload = {
    items: extractedData.items,
    analyze: batchAnalyzeCheckbox.checked,
  };

  chrome.runtime.sendMessage({ type: "SAVE_BATCH", payload }, (res) => {
    importBatchBtn.disabled = false;
    if (!res?.ok) {
      setStatus(`Batch error: ${res?.error || "Failed to import"}`);
      return;
    }
    setStatus(
      `Done!\nSaved new: ${res.saved}\nSkipped duplicates: ${res.skipped_duplicates}\nErrors: ${res.errors}`
    );
  });
});

init();
