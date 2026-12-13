import { spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";
import assert from "node:assert/strict";
import { chromium } from "playwright";

const __dirname = dirname(fileURLToPath(import.meta.url));
const root = resolve(__dirname, "..");
const port = 4207;

function startServer() {
  return spawn("python", ["-m", "http.server", String(port), "--bind", "127.0.0.1"], {
    cwd: root,
    stdio: ["ignore", "pipe", "pipe"]
  });
}

function wait(ms) {
  return new Promise(resolveWait => setTimeout(resolveWait, ms));
}

async function waitForServer() {
  const deadline = Date.now() + 10000;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/frekans_rapor_v1.html`, { cache: "no-store" });
      if (response.ok) return;
    } catch {}
    await wait(150);
  }
  throw new Error("static server did not start");
}

function buildSeries(offset = 0) {
  const length = 4096;
  const values = Array.from({ length }, (_, index) => (
    50
    + 0.02 * Math.sin(2 * Math.PI * 0.12 * index)
    + 0.012 * Math.sin(2 * Math.PI * 0.18 * index)
    + offset
  ));
  for (let index = 600; index < 608; index += 1) values[index] = NaN;
  for (let index = 2200; index < 2224; index += 1) values[index] = NaN;
  return values;
}

const server = startServer();
let browser;

try {
  await waitForServer();
  browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const consoleIssues = [];
  page.on("console", message => {
    if (message.type() === "error") consoleIssues.push(message.text());
  });
  page.on("pageerror", error => consoleIssues.push(error.stack || error.message));
  await page.goto(`http://127.0.0.1:${port}/frekans_rapor_v1.html#/analysis`, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => window.FrequencyAnalysisCore && window.echarts);

  const checks = await page.evaluate(async ({ tr, de }) => {
    const makeCurrent = date => ({
      date,
      rawSeries: { tr, de },
      displaySeries: { tr, de },
      analysisSeries: { tr, de },
      tr,
      de,
      overall: { pairedCount: tr.length }
    });
    const outcomes = [];
    const forbidden = {
      tr: ["Zoom Sıfırla", "Window Quality", "Spectral Peaks"],
      en: ["Görünümü Sıfırla", "Pencere Kalitesi", "Spektral Tepeler"]
    };

    for (const language of ["tr", "en"]) {
      setLanguage(language);
      for (const type of ["psd", "spectrogram"]) {
        document.querySelector("#analysisTypeSelect").value = type;
        document.querySelector("#analysisSourceSelect").value = "tr";
        document.querySelector("#analysisDateMode").value = "single";
        document.querySelector("#analysisDateSelect").value = "2026-01-01";
        document.querySelector("#analysisStartDate").value = "2026-01-01";
        document.querySelector("#analysisEndDate").value = "2026-01-01";
        document.querySelector("#analysisResolution").value = "1s";
        document.querySelector("#bandMin").value = "0.05";
        document.querySelector("#bandMax").value = "0.25";
        document.querySelector("#windowSec").value = "300";
        document.querySelector("#stepSec").value = type === "psd" ? "128" : "64";
        updateAnalysisParameterPanel();
        renderAnalysisEmptyState(type);
        const emptyText = document.querySelector("#analysisTableDescription")?.textContent || "";
        state.current = makeCurrent("2026-01-01");
        const prepared = prepareAnalysisInput(type, "tr", state.current);
        state.analysis.sampling = prepared.sampling;
        const workerResult = type === "psd"
          ? FrequencyAnalysisCore.computeWelchPsd(prepared.series, workerAnalysisParameters(type))
          : FrequencyAnalysisCore.computeStftSpectrogram(prepared.series, workerAnalysisParameters(type));
        const result = computeAnalysisResult(type, "tr", state.current, ["2026-01-01"], workerResult, prepared);
        state.analysis.lastResult = result;
        renderAnalysisResult(result);
        renderReportPreview();
        const topOf = selector => {
          const node = document.querySelector(selector);
          return node ? node.getBoundingClientRect().top : null;
        };
        const tablePanel = document.querySelector("#analysisTableTitle")?.closest(".panel");
        const domOrder = {
          cardsTop: topOf("#analysisResultCards"),
          chartTop: topOf("#oscChartWrapper"),
          tableTop: tablePanel ? tablePanel.getBoundingClientRect().top : null,
          technicalTop: topOf("#spectralDetailSummary")
        };
        const defaultActiveDetailsTab = document.querySelector(".spectral-analysis-details .spectral-tab.is-active")?.dataset.spectralTab || "";
        const detailTabs = [...document.querySelectorAll(".spectral-analysis-details [data-spectral-tab]")].map(button => button.textContent.trim());
        const displayedRegionRows = document.querySelectorAll(".spectral-analysis-details tr[data-spectral-detail-kind='region']").length;
        let displayedQualityRows = 0;
        let qualitySummaryText = "";
        if (type === "spectrogram") {
          document.querySelector(".spectral-analysis-details [data-spectral-tab='quality']")?.click();
          displayedQualityRows = document.querySelectorAll(".spectral-analysis-details tr[data-spectral-detail-kind='quality']").length;
          qualitySummaryText = document.querySelector(".spectral-empty-summary")?.textContent.trim() || "";
          document.querySelector(".spectral-analysis-details [data-spectral-tab='regions']")?.click();
        }
        const captured = [];
        const originalDownload = window.downloadBlob;
        window.downloadBlob = (filename, content, mimeType) => captured.push({ filename, content, mimeType });
        try {
          exportAnalysisJson();
          exportAnalysisCsv();
        } finally {
          window.downloadBlob = originalDownload;
        }
        const json = JSON.parse(captured.find(item => item.filename === "analysis-result.json")?.content || "{}");
        const csv = captured.find(item => item.filename === "analysis-events.csv")?.content || "";
        const chart = state.oscillationChart.getOption();
        const text = [
          document.querySelector("#analysisLab")?.innerText || "",
          document.querySelector("#analysisDetailSummary")?.innerText || "",
          document.querySelector("#spectralDetailSummary")?.innerText || "",
          document.querySelector("#analysisEventsHead")?.innerText || "",
          document.querySelector("#analysisEventsBody")?.innerText || "",
          document.querySelector("#analysisReportPreview")?.innerText || ""
        ].join("\n");
        const spectralDetailText = document.querySelector("#spectralDetailSummary")?.innerText || "";
        const resultCards = [...document.querySelectorAll("#analysisResultCards .analysis-result-card")]
          .map(card => ({
            label: card.querySelector(".label")?.textContent.trim() || "",
            value: card.querySelector(".value")?.textContent.trim() || "",
            text: card.textContent.trim()
          }));
        const firstRow = type === "spectrogram"
          ? document.querySelector(".spectral-analysis-details tr.event-row")
          : document.querySelector("#analysisEventsBody tr.event-row");
        if (firstRow) firstRow.click();
        const zoomAfterRowClick = state.oscillationChart.getOption().dataZoom?.some(zoom => zoom.startValue !== undefined || zoom.endValue !== undefined) || false;
        outcomes.push({
          language,
          type,
          title: result.title,
          description: result.description,
          emptyText,
          tableTitle: document.querySelector("#analysisTableTitle")?.textContent || "",
          tableHeaders: [...document.querySelectorAll("#analysisEventsHead th")].map(th => th.textContent.trim()),
          domOrder,
          detailTabs,
          defaultActiveDetailsTab,
          displayedRegionRows,
          displayedQualityRows,
          qualitySummaryText,
          infoButtonCount: document.querySelectorAll(".metric-info-button").length,
          technicalAdvancedSummary: document.querySelector("#spectralDetailSummary summary")?.textContent.trim() || "",
          technicalMainLabels: [...document.querySelectorAll("#spectralDetailSummary .spectral-primary-metrics .analysis-detail-item .metric-label")].map(node => node.textContent.trim()),
          cards: resultCards.map(card => card.text),
          cardPairs: resultCards,
          spectralDetailText,
          forbiddenHits: forbidden[language].filter(fragment => text.includes(fragment)),
          rawEnumHits: ["constant", "segment-mean", "FFT zero-padding to next power of two", "Welch averaging — log", "Welch ortalaması — log"]
            .filter(fragment => text.includes(fragment)),
          englishTurkishSecondHits: language === "en" ? [...text.matchAll(/\b\d+(?:[\.,]\d+)? sn\b/g)].map(match => match[0]) : [],
          requestedSegmentSeconds: json.metadata?.parameters?.spectral?.requestedSegmentSeconds,
          effectiveSegmentSamples: json.metadata?.parameters?.spectral?.effectiveSegmentSamples,
          fftLengthSamples: json.metadata?.parameters?.spectral?.fftLengthSamples,
          fftBinSpacingHz: json.metadata?.parameters?.spectral?.fftBinSpacingHz,
          effectiveSpectralResolutionHz: json.metadata?.parameters?.spectral?.effectiveSpectralResolutionHz,
          frequencyResolutionHz: json.metadata?.parameters?.spectral?.frequencyResolutionHz,
          units: json.metadata?.parameters?.spectral?.units,
          dataTimezone: json.metadata?.parameters?.spectral?.dataTimezone,
          displayTimezone: json.metadata?.parameters?.spectral?.displayTimezone,
          utcOffset: json.metadata?.parameters?.spectral?.utcOffset,
          displaySummaryMode: json.metadata?.parameters?.spectral?.displaySummaryMode,
          calculationResolutionSeconds: json.metadata?.parameters?.spectral?.calculationResolutionSeconds,
          acceptedSegmentCount: json.metadata?.parameters?.spectral?.acceptedSegmentCount,
          rejectedSegmentCount: json.metadata?.parameters?.spectral?.rejectedSegmentCount,
          totalImputedSampleCount: json.metadata?.parameters?.spectral?.totalImputedSampleCount,
          csvHasRequestedSegment: csv.includes("requestedSegmentSeconds"),
          csvHasEffectiveSegment: csv.includes("effectiveSegmentSamples"),
          csvHasFftLength: csv.includes("fftLengthSamples"),
          csvHasFftBinSpacing: csv.includes("fftBinSpacingHz"),
          csvHasEffectiveSpectralResolution: csv.includes("effectiveSpectralResolutionHz"),
          csvHasTimezone: csv.includes("dataTimezone") && csv.includes("displayTimezone"),
          csvHasDisplaySummary: csv.includes("displaySummaryMode") && csv.includes("calculationResolutionSeconds"),
          csvHasDbReference: csv.includes("dB re 1 Hz²/Hz"),
          csvHasQuality: csv.includes("totalImputedSampleCount"),
          exportRowCount: state.analysis.lastResult?.exportRows?.length || 0,
          visibleQualityLimitOk: displayedQualityRows <= 50,
          visibleRegionLimitOk: displayedRegionRows <= 50,
          csvPreservesFullQualityRows: type !== "spectrogram" || csv.split("\n").length > displayedQualityRows + 20,
          downloads: captured.map(item => item.filename),
          seriesNames: chart.series?.map(series => series.name || "") || [],
          hasVisualMap: Boolean(chart.visualMap),
          tooltipText: chart.tooltip ? "configured" : "",
          zoomAfterRowClick
        });
      }
    }
    return outcomes;
  }, { tr: buildSeries(), de: buildSeries(0.0002) });

  assert.equal(checks.length, 4);
  for (const item of checks) {
    assert.equal(item.forbiddenHits.length, 0, `Localization leftovers: ${JSON.stringify(item)}`);
    assert.equal(item.rawEnumHits.length, 0, `Visible spectral details should localize engine enums: ${JSON.stringify(item)}`);
    assert.notEqual(item.description, item.emptyText, `Completed result should not keep the empty-state description: ${JSON.stringify(item)}`);
    assert.equal(item.englishTurkishSecondHits.length, 0, `English UI should not show Turkish second units: ${JSON.stringify(item)}`);
    assert.equal(item.requestedSegmentSeconds, 300, `Requested segment missing: ${JSON.stringify(item)}`);
    assert.equal(item.effectiveSegmentSamples, 300, `Effective segment missing: ${JSON.stringify(item)}`);
    assert.equal(item.fftLengthSamples, 512, `FFT length missing: ${JSON.stringify(item)}`);
    assert.equal(item.frequencyResolutionHz, 1 / 512, `Frequency resolution wrong: ${JSON.stringify(item)}`);
    assert.equal(item.fftBinSpacingHz, 1 / 512, `FFT bin spacing wrong: ${JSON.stringify(item)}`);
    assert(item.effectiveSpectralResolutionHz > item.fftBinSpacingHz, `Effective spectral resolution should be wider than zero-padded FFT bin spacing: ${JSON.stringify(item)}`);
    assert.equal(item.calculationResolutionSeconds, 1, `Spectral calculations should stay on one-second data: ${JSON.stringify(item)}`);
    assert(item.displaySummaryMode, `Display summary mode should be exported: ${JSON.stringify(item)}`);
    assert(item.dataTimezone && item.displayTimezone && item.utcOffset, `Timezone metadata missing: ${JSON.stringify(item)}`);
    assert(Number.isFinite(item.acceptedSegmentCount), `Accepted segment metadata missing: ${JSON.stringify(item)}`);
    assert(Number.isFinite(item.rejectedSegmentCount), `Rejected segment metadata missing: ${JSON.stringify(item)}`);
    assert(Number.isFinite(item.totalImputedSampleCount), `Imputation metadata missing: ${JSON.stringify(item)}`);
    assert(item.csvHasRequestedSegment && item.csvHasEffectiveSegment && item.csvHasFftLength && item.csvHasFftBinSpacing && item.csvHasEffectiveSpectralResolution && item.csvHasTimezone && item.csvHasDisplaySummary && item.csvHasQuality, `CSV metadata missing: ${JSON.stringify(item)}`);
    assert(item.downloads.includes("analysis-result.json") && item.downloads.includes("analysis-events.csv"));
    assert(item.zoomAfterRowClick, `Table row should zoom chart: ${JSON.stringify(item)}`);
    assert(item.domOrder.cardsTop !== null && item.domOrder.chartTop !== null && item.domOrder.tableTop !== null && item.domOrder.technicalTop !== null, `Spectral DOM order anchors missing: ${JSON.stringify(item)}`);
    assert(item.domOrder.chartTop >= item.domOrder.cardsTop, `Chart should be below KPI cards: ${JSON.stringify(item)}`);
    assert(item.domOrder.tableTop >= item.domOrder.chartTop, `Result tables/details should not appear before the chart: ${JSON.stringify(item)}`);
    assert(item.domOrder.technicalTop >= item.domOrder.tableTop, `Technical details should appear after chart-bottom results: ${JSON.stringify(item)}`);
    assert(item.infoButtonCount >= 6, `Spectral terms should expose accessible help buttons: ${JSON.stringify(item)}`);
    assert(item.technicalAdvancedSummary.includes(item.language === "tr" ? "Tüm ayrıntıları" : "Show all details"), `Advanced technical details summary missing: ${JSON.stringify(item)}`);
    assert(item.technicalMainLabels.some(label => /Örnekleme|Sample rate/.test(label)), `Simplified metric card should keep sample rate: ${JSON.stringify(item)}`);
    assert(!item.technicalMainLabels.some(label => /^Nyquist$|Source time zone|Kaynak zaman dilimi|Window function|Pencere fonksiyonu|Detrend|Segment trend/.test(label)), `Advanced-only metrics should not stay in the primary technical grid: ${JSON.stringify(item)}`);
    if (item.type === "psd") {
      assert(/Welch|PSD/.test(item.title));
      assert(item.emptyText.includes(item.language === "tr" ? "güç spektral yoğunluğu" : "power spectral density"));
      assert(item.tableHeaders.some(header => /SNR|Gürültü|noise/i.test(header)));
      assert(!item.tableHeaders.some(header => /Durum|Status|Güven|Confidence/i.test(header)), `Secondary PSD columns should move out of the default table: ${JSON.stringify(item)}`);
      assert(item.seriesNames.some(name => /Peak|Tepe|Noise|Gürültü|95|Nyquist/i.test(name)));
    } else {
      assert(/Spektrogram|Spectrogram/.test(item.title));
      assert(item.emptyText.includes(item.language === "tr" ? "zaman içindeki değişimi" : "changes over time"));
      assert.equal(item.tableTitle, item.language === "tr" ? "Analiz Ayrıntıları" : "Analysis Details", `Spectrogram details title wrong: ${JSON.stringify(item)}`);
      assert(item.detailTabs.includes(item.language === "tr" ? "Anlamlı Bölgeler" : "Meaningful Regions"), `Meaningful regions tab missing: ${JSON.stringify(item)}`);
      assert(item.detailTabs.includes(item.language === "tr" ? "Veri Kalitesi" : "Data Quality"), `Data quality tab missing: ${JSON.stringify(item)}`);
      assert.equal(item.defaultActiveDetailsTab, "regions", `Meaningful regions should be the default tab: ${JSON.stringify(item)}`);
      assert.equal(item.visibleRegionLimitOk, true, `Visible spectrogram regions should be capped at 50: ${JSON.stringify(item)}`);
      assert.equal(item.visibleQualityLimitOk, true, `Visible quality rows should be capped at 50: ${JSON.stringify(item)}`);
      assert(item.exportRowCount > 50, `JSON export should preserve the full quality-row list: ${JSON.stringify(item)}`);
      assert.equal(item.csvPreservesFullQualityRows, true, `CSV export should preserve more than the visible quality rows: ${JSON.stringify(item)}`);
      assert(item.hasVisualMap, "Spectrogram should show a color scale.");
      assert.equal(item.units, "dB re 1 Hz²/Hz", `Spectrogram unit metadata missing: ${JSON.stringify(item)}`);
      assert.equal(item.csvHasDbReference, true, `Spectrogram CSV dB reference missing: ${JSON.stringify(item)}`);
      const psdCard = item.cardPairs.find(card => /PSD|Tepe güç seviyesi|Peak power level/.test(card.label));
      assert(psdCard && /-?\d/.test(psdCard.value) && /dB re 1 Hz²\/Hz/.test(psdCard.value), `Spectrogram PSD KPI should show a numeric dB level, not only the unit: ${JSON.stringify(item)}`);
      assert(item.seriesNames.some(name => /Ridge|Sırt|Invalid|Geçersiz|Quality|Kalite/i.test(name)));
    }
  }

  const cleanSpectrogramSeries = await page.evaluate(({ tr, de }) => {
    setLanguage("en");
    document.querySelector("#analysisTypeSelect").value = "spectrogram";
    document.querySelector("#analysisSourceSelect").value = "tr";
    document.querySelector("#analysisDateMode").value = "single";
    document.querySelector("#analysisDateSelect").value = "2026-01-03";
    document.querySelector("#analysisStartDate").value = "2026-01-03";
    document.querySelector("#analysisEndDate").value = "2026-01-03";
    document.querySelector("#analysisResolution").value = "1s";
    document.querySelector("#bandMin").value = "0.05";
    document.querySelector("#bandMax").value = "0.25";
    document.querySelector("#windowSec").value = "300";
    document.querySelector("#stepSec").value = "64";
    updateAnalysisParameterPanel();
    state.current = {
      date: "2026-01-03",
      rawSeries: { tr, de },
      displaySeries: { tr, de },
      analysisSeries: { tr, de },
      tr,
      de,
      overall: { pairedCount: tr.length }
    };
    const prepared = prepareAnalysisInput("spectrogram", "tr", state.current);
    const workerResult = FrequencyAnalysisCore.computeStftSpectrogram(prepared.series, workerAnalysisParameters("spectrogram"));
    const result = computeAnalysisResult("spectrogram", "tr", state.current, ["2026-01-03"], workerResult, prepared);
    state.analysis.lastResult = result;
    renderAnalysisResult(result);
    document.querySelector(".spectral-analysis-details [data-spectral-tab='quality']")?.click();
    return {
      invalidWindowCount: workerResult.invalidWindowCount,
      imputedWindowCount: workerResult.imputedWindowCount,
      seriesNames: state.oscillationChart.getOption().series?.map(series => series.name || "") || [],
      qualityTableCount: document.querySelectorAll(".spectral-analysis-details[data-active-tab='quality'] table").length,
      qualitySummaryText: document.querySelector(".spectral-empty-summary")?.textContent.trim() || ""
    };
  }, {
    tr: Array.from({ length: 4096 }, (_, index) => 50 + 0.02 * Math.sin(2 * Math.PI * 0.12 * index)),
    de: Array.from({ length: 4096 }, (_, index) => 50 + 0.02 * Math.sin(2 * Math.PI * 0.12 * index) + 0.0002)
  });
  assert.equal(cleanSpectrogramSeries.invalidWindowCount, 0);
  assert.equal(cleanSpectrogramSeries.imputedWindowCount, 0);
  assert.equal(cleanSpectrogramSeries.qualityTableCount, 0, `Clean spectrogram should summarize quality instead of rendering an empty table: ${JSON.stringify(cleanSpectrogramSeries)}`);
  assert.match(cleanSpectrogramSeries.qualitySummaryText, /All .* windows were used/i);
  assert(!cleanSpectrogramSeries.seriesNames.some(name => /Invalid|Geçersiz|Quality|Kalite|Imputation|Doldur/i.test(name)), `Clean spectrogram should not render mask/quality overlay series: ${JSON.stringify(cleanSpectrogramSeries)}`);

  const dateSync = await page.evaluate(() => {
    setLanguage("tr");
    document.querySelector("#analysisTypeSelect").value = "psd";
    updateAnalysisParameterPanel();
    document.querySelector("#analysisDateMode").value = "single";
    document.querySelector("#analysisDateSelect").value = "2026-01-04";
    document.querySelector("#analysisDateSelect").dispatchEvent(new Event("change", { bubbles: true }));
    const afterMain = {
      main: document.querySelector("#analysisDateSelect").value,
      start: document.querySelector("#analysisStartDate").value,
      end: document.querySelector("#analysisEndDate").value
    };
    document.querySelector("#analysisStartDate").value = "2026-01-05";
    document.querySelector("#analysisStartDate").dispatchEvent(new Event("change", { bubbles: true }));
    const afterStart = {
      main: document.querySelector("#analysisDateSelect").value,
      start: document.querySelector("#analysisStartDate").value,
      end: document.querySelector("#analysisEndDate").value
    };
    return { afterMain, afterStart };
  });
  assert.deepEqual(dateSync.afterMain, { main: "2026-01-04", start: "2026-01-04", end: "2026-01-04" });
  assert.deepEqual(dateSync.afterStart, { main: "2026-01-05", start: "2026-01-05", end: "2026-01-05" });

  const invalidMessage = await page.evaluate(() => {
    setLanguage("en");
    document.querySelector("#analysisTypeSelect").value = "psd";
    document.querySelector("#bandMin").value = "0.4";
    document.querySelector("#bandMax").value = "0.8";
    document.querySelector("#windowSec").value = "300";
    updateAnalysisParameterPanel();
    const current = {
      date: "2026-01-01",
      rawSeries: { tr: new Float64Array(1024).fill(50), de: new Float64Array(1024).fill(50) },
      displaySeries: { tr: new Float64Array(1024).fill(50), de: new Float64Array(1024).fill(50) },
      analysisSeries: { tr: new Float64Array(1024).fill(50), de: new Float64Array(1024).fill(50) },
      tr: new Float64Array(1024).fill(50),
      de: new Float64Array(1024).fill(50),
      overall: { pairedCount: 1024 }
    };
    state.current = current;
    try {
      const prepared = prepareAnalysisInput("psd", "tr", current);
      computeAnalysisResult("psd", "tr", current, ["2026-01-01"], null, prepared);
    } catch (error) {
      return error?.message || String(error);
    }
    return "";
  });
  assert.match(invalidMessage, /Nyquist|maxHz|frequency/i);

  const cancellation = await page.evaluate(async ({ tr, de }) => {
    const originalPrepare = prepareDailyContext;
    let calls = 0;
    const buildCurrent = date => ({ date, rawSeries: { tr, de }, displaySeries: { tr, de }, analysisSeries: { tr, de }, tr, de, overall: { pairedCount: tr.length } });
    prepareDailyContext = async () => {
      calls += 1;
      const call = calls;
      await new Promise(resolve => setTimeout(resolve, call === 1 ? 180 : 10));
      return buildCurrent(call === 1 ? "2026-01-01" : "2026-01-02");
    };
    try {
      setLanguage("en");
      document.querySelector("#analysisTypeSelect").value = "spectrogram";
      document.querySelector("#analysisSourceSelect").value = "tr";
      document.querySelector("#analysisDateMode").value = "single";
      document.querySelector("#bandMin").value = "0.05";
      document.querySelector("#bandMax").value = "0.25";
      document.querySelector("#windowSec").value = "300";
      document.querySelector("#stepSec").value = "64";
      updateAnalysisParameterPanel();
      const first = runAnalysisLab();
      await new Promise(resolve => setTimeout(resolve, 30));
      cancelAnalysis();
      document.querySelector("#analysisTypeSelect").value = "psd";
      const second = runAnalysisLab();
      await Promise.allSettled([first, second]);
      return {
        calls,
        running: state.analysis.running,
        resultType: state.analysis.lastResult?.type,
        lastDate: state.current?.date,
        status: document.querySelector("#analysisStatus")?.textContent || ""
      };
    } finally {
      prepareDailyContext = originalPrepare;
    }
  }, { tr: buildSeries(), de: buildSeries(0.0002) });
  assert.equal(cancellation.calls, 2);
  assert.equal(cancellation.running, false);
  assert.equal(cancellation.resultType, "psd");
  assert.equal(cancellation.lastDate, "2026-01-02");

  await page.setViewportSize({ width: 390, height: 820 });
  await wait(150);
  const mobileOk = await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1);
  assert.equal(mobileOk, true, "Spectral analysis mobile view should not create page horizontal scroll.");

  assert.deepEqual(consoleIssues, []);
  console.log("frontend_spectral_playwright ok");
} finally {
  await browser?.close();
  server.kill();
}
