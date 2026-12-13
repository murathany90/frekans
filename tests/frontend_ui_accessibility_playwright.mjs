import assert from "node:assert/strict";
import { chromium } from "playwright";

const baseUrl = process.env.APP_URL || "http://127.0.0.1:8080/frekans_rapor_v1.html";
const browser = await chromium.launch({ headless: true });

async function checkTabs(page, width) {
  const layout = await page.locator(".tabs").evaluate(list => ({
    overflow: document.documentElement.scrollWidth - window.innerWidth,
    selected: list.querySelectorAll('[role="tab"][aria-selected="true"][tabindex="0"]').length,
    tabs: [...list.querySelectorAll('[role="tab"]')].map(tab => ({
      panel: document.getElementById(tab.getAttribute("aria-controls"))?.getAttribute("aria-labelledby") === tab.id,
      overflow: tab.scrollWidth - tab.clientWidth,
      height: tab.offsetHeight,
      name: tab.textContent
    }))
  }));
  assert.equal(layout.tabs.length, 6);
  assert.equal(layout.selected, 1);
  assert.ok(layout.overflow <= 1, "Page overflows at " + width);
  for (const tab of layout.tabs) {
    assert.ok(tab.panel && tab.overflow <= 1 && tab.height >= 38, width + "px " + JSON.stringify(tab));
  }
}

async function checkCalendar(page, toggle, grid, date) {
  const button = page.locator("#" + toggle);
  await button.focus();
  await page.keyboard.press("Enter");
  assert.equal(await button.getAttribute("aria-expanded"), "true");
  const selected = page.locator("#" + grid + ' button[aria-pressed="true"]:focus');
  assert.equal(await selected.getAttribute("data-date"), await page.inputValue("#" + date));
  assert.ok(await selected.getAttribute("aria-label"));
  await page.locator("#" + grid + " button").first().focus();
  await page.keyboard.press("ArrowLeft");
  const previous = await page.locator("#" + grid + " button:focus").getAttribute("data-date");
  assert.ok(Number(previous.slice(-2)) >= 28, "ArrowLeft must cross month boundaries");
  await page.keyboard.press("ArrowRight");
  assert.match(await page.locator("#" + grid + " button:focus").getAttribute("data-date"), /-01$/);
  await page.keyboard.press("Escape");
  assert.equal(await button.getAttribute("aria-expanded"), "false");
  assert.equal(await page.evaluate(() => document.activeElement.id), toggle);
}

try {
  const page = await browser.newPage({ reducedMotion: "reduce", viewport: { width: 390, height: 844 } });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(baseUrl + "?lang=tr#/daily", { waitUntil: "networkidle" });
  await page.waitForFunction(() => document.querySelector("#dateSelect").value);
  for (const language of ["tr", "en"]) {
    if (language === "en") await page.click("#langToggle");
    assert.equal(await page.locator("html").getAttribute("lang"), language);
    for (const width of [320, 390, 768, 960, 1440]) {
      await page.setViewportSize({ width, height: 844 });
      await checkTabs(page, width);
    }
  }

  await page.setViewportSize({ width: 320, height: 844 });
  await checkCalendar(page, "calToggle", "calGrid", "dateSelect");
  await page.click("#filterToggleBtn");
  assert.equal(await page.getAttribute("#filterToggleBtn", "aria-expanded"), "true");
  await page.keyboard.press("Escape");
  assert.equal(await page.getAttribute("#filterToggleBtn", "aria-expanded"), "false");

  const dailyDate = await page.inputValue("#dateSelect");
  await page.focus('[data-tab="tab-chart"]');
  await page.keyboard.press("ArrowRight");
  assert.equal(await page.locator(".tab-button:focus").getAttribute("data-tab"), "tab-oscillation");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#tab-oscillation.active #analysisEmptyState");
  await checkCalendar(page, "analysisCalToggle", "analysisCalGrid", "analysisDateSelect");
  await page.focus('[data-tab="tab-oscillation"]');
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.waitForSelector("#tab-settings.active");
  await page.keyboard.press("ArrowLeft");
  await page.keyboard.press("Home");
  assert.equal(await page.locator(".tab-button:focus").getAttribute("data-tab"), "tab-regions");
  assert.equal(await page.inputValue("#dateSelect"), dailyDate, "Tab keys changed the daily date");
  await page.focus("#clearDataBtn");
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "deFiles");
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "trFiles");
  assert.deepEqual(errors, []);
  console.log("frontend_ui_accessibility_playwright ok");
} finally {
  await browser.close();
}
