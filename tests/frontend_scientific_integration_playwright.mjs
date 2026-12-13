import assert from "node:assert/strict";
import { chromium } from "playwright";

const base = process.env.APP_URL || "http://127.0.0.1:8080/frekans_rapor_v1.html";
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1024, height: 768 } });
const errors = [];
page.on("pageerror", error => errors.push(error.message));
page.on("response", response => { if (response.status() >= 400) errors.push(response.status() + " " + response.url()); });
page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });

try {
  await page.goto(base + "#/regions?country=TR", {waitUntil:"networkidle"});
  const manual = await page.evaluate(async () => {
    const data = [
      "Tarih;Saat;Sayaç;Sistem Frekansı\n08.12.2026;00:00:49;50;48,959",
      "00:00:49\t50,000\t48,959",
      "unknown;00:00:49;50;48,959;08.12.2026"
    ];
    const url = URL.createObjectURL(new Blob([document.getElementById("parserWorkerSource").textContent],
      { type: "text/javascript" }));
    try {
      return await Promise.all(data.map(text => new Promise((resolve, reject) => {
        const worker = new Worker(url);
        worker.onerror = event => { worker.terminate(); reject(new Error(event.message)); };
        worker.onmessage = ({ data: result }) => {
          if (result.type === "progress") return;
          worker.terminate();
          if (result.type === "error") return reject(new Error(result.message));
          resolve(result.days.map(day => [day.date, Math.round(new Float32Array(day.buffer)[49] * 1000)]));
        };
        worker.postMessage({ cmd: "parse", source: "tr", files: [new File([text], "20261208.csv")] });
      })));
    } finally {
      URL.revokeObjectURL(url);
    }
  });
  assert.deepEqual(manual, [[["2026-12-08", 48959]], [["2026-12-08", 48959]], []]);

  const alignment = await page.evaluate(() => {
    const probes = [];
    for (const [date, size, start] of [["2027-03-28", 82800, 7200], ["2027-10-31", 90000, 3600]]) {
      state.de.clear();
      const data = new Int16Array(size);
      data[0] = -30000;
      data[size - 1] = 20000;
      const day = decodeFrequencyBinary(data.buffer, {expectedSamples:size});
      state.de.set(date, day);
      const series = alignedEuropeanDay(date, getAlignment(date, "utcAuto"));
      const next = addDays(date, 1);
      const following = alignedEuropeanDay(next, getAlignment(next, "utcAuto"));
      probes.push([day.length, series[start], following[start + size - 86401]]);
    }
    let rejected = false;
    try { decodeFrequencyBinary(new ArrayBuffer(4), {expectedSamples:86400}); } catch { rejected = true; }
    return { probes, rejected };
  });
  assert.deepEqual(alignment, {probes:[[82800,47,52],[90000,47,52]],rejected:true});

  const ranges = await page.evaluate(async () => {
    state.dataMode = "manual";
    state.tr.clear();
    state.de.clear();
    const dates = ["2026-12-31", "2027-01-01"];
    for (const [k, date] of dates.entries()) {
      state.tr.set(date, Float32Array.from({length:86400}, (_, i) => 50 + 0.025 * Math.sin(2*Math.PI*(k ? 0.1875 : 0.125)*i)));
    }
    activateTab("tab-oscillation", false);
    updateDateSelect();
    $("analysisTypeSelect").value = "psd";
    $("analysisSourceSelect").value = "tr";
    updateAnalysisAvailability();
    $("analysisDateMode").value = "range";
    $("analysisStartDate").value = dates[0];
    $("analysisEndDate").value = dates[1];
    $("windowSec").value = "256";
    $("stepSec").value = "128";
    $("bandMin").value = "0.05";
    $("bandMax").value = "0.25";
    await runAnalysisLab();
    const result = state.analysis.lastResult;
    if (!result?.chart?.welch) throw new Error($("analysisStatus").textContent);
    const welch = result.chart.welch;
    const powers = [0.125,0.1875].map(f => welch.psd[welch.frequencies.indexOf(f)]);
    const metadata = result.metadata;
    const preview = $("analysisReportPreview").textContent;
    const reportVisible = !$("analysisExport").hidden;
    $("analysisTypeSelect").value = "spectrogram";
    updateAnalysisAvailability();
    $("analysisDateMode").value = "range";
    $("analysisStartDate").value = dates[0];
    $("analysisEndDate").value = dates[1];
    $("windowSec").value = "256";
    $("stepSec").value = "256";
    $("bandMin").value = "0.05";
    $("bandMax").value = "0.25";
    await runAnalysisLab();
    const spectrogram = state.analysis.lastResult?.chart?.spectrogram;
    if (!spectrogram) throw new Error($("analysisStatus").textContent);
    const early = spectrogram.ridgePoints.find(point => point.accepted && point.timeSeconds > 1024);
    const late = spectrogram.ridgePoints.find(point => point.accepted && point.timeSeconds > 88000);
    const spectrogramCheck = [early?.frequencyHz, late?.frequencyHz,
      state.analysis.lastResult.metadata.sampling.totalSamples, spectrogram.analysisStartEpochMs];
    state.tr.set("2027-01-03", state.tr.get(dates[1]));
    const gap = await prepareSpectralRange("psd", "tr", [dates[1], "2027-01-03"]);
    const controller = new AbortController();
    controller.abort();
    const aborted = await prepareDailyContext(dates[0], "utcAuto", {signal: controller.signal})
      .then(() => false, error => error.name === "AbortError");
    $("analysisTypeSelect").value = "oscillation";
    updateAnalysisParameterPanel();
    const select = $("oscDampingMethod");
    const methods = Array.from(select.options, opt => {
      select.value = opt.value;
      const params = workerAnalysisParameters("oscillation");
      return params.dampingMethod;
    });
    return {
      powers, reportVisible, preview: preview.slice(0,160), dates:metadata.parameters.dateRange,
      count:metadata.sampling.totalSamples, start:metadata.parameters.calculation.analysisStartEpochMs,
      missing:gap.input.sampling.missingRatio, aborted, methods, spectrogramCheck,
      visible: !select.closest("[data-param-key]").hidden
    };
  });
  assert.deepEqual(ranges.dates, ["2026-12-31","2027-01-01"]);
  assert.equal(ranges.start, Date.parse("2026-12-30T21:00:00Z"));
  assert.equal(ranges.count, 172800);
  assert.ok(ranges.powers.every(power => power > 0.01), JSON.stringify(ranges));
  assert.deepEqual(ranges.spectrogramCheck, [0.125, 0.1875, 172800, Date.parse("2026-12-30T21:00:00Z")]);
  assert.ok(Math.abs(ranges.missing - 1/3) < 1e-10);
  assert.equal(ranges.aborted, true);
  assert.equal(ranges.visible, true);
  assert.equal(ranges.reportVisible, true);
  assert.match(ranges.preview, /2026.*2027/);
  assert.deepEqual(ranges.methods, ["envelope-regression","log-decrement","damped-sinusoid-fit","matrix-pencil"]);
  assert.deepEqual(errors, []);
  console.log("scientific integration ok", ranges.powers);
} finally {
  await browser.close();
}
