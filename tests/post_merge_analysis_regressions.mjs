import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { FrequencyAnalysisCore, computeBasicStats, computeRocof, computeCrossCorrelation, computeWelchPsd, computeStftSpectrogram, computeDailyFrequencyTrend, computeCoherenceAndCrossPsd, computeMagnitudeSquaredCoherence, computeCrossPowerSpectralDensity } from "../assets/analysis-core.mjs";
const html = readFileSync(new URL("../frekans_rapor_v1.html", import.meta.url), "utf8");
function fn(name) {
  const start = html.indexOf("    function " + name + "(");
  assert.ok(start >= 0, name);
  const end = html.indexOf("\n    }", start);
  assert.ok(end > start, name);
  return html.slice(start, end + 6);
}
const helpers = new Function("state", "isValidFrequency", "sourceSeries", fn("measuredAnalysisSeries") + "\n" + fn("combineSeries") + "\nreturn { measuredAnalysisSeries, combineSeries };")({settings:{nominalFrequency:50}}, Number.isFinite, () => null);
const tr = Float64Array.from({length: 1024}, (_, i) => 50 + 0.04*Math.sin(2*Math.PI*0.125*i));
const de = Float64Array.from({length: 1024}, (_, i) => 50 - 0.02*Math.sin(2*Math.PI*0.125*i));
const diff = helpers.measuredAnalysisSeries("diff", {rawSeries:{tr,de}});
const half = helpers.measuredAnalysisSeries("differential", {rawSeries:{tr,de}});
assert.ok(Math.abs(diff[2] - (tr[2] - de[2])) < 1e-4, "diff must be 0-centered TR-CE");
assert.ok(Math.abs(half[2] / diff[2] - 0.5) < 1e-4, "differential amplitude must be 0.5x diff");
assert.ok(Math.abs(helpers.combineSeries(tr,de,"differential")[2] - half[2]) < 1e-5);
const opt={segmentLength:256,minHz:0.05,maxHz:0.25};
for (const detrend of ["constant", "none"]) {
  const detrendOpt={...opt,detrend};
  const p1=computeWelchPsd(diff,detrendOpt).peaks[0].psd, p2=computeWelchPsd(half,detrendOpt).peaks[0].psd;
  assert.ok(Math.abs(p2/p1-0.25)<1e-4, `PSD ratio must be 0.25 (-6.0206 dB) with detrend=${detrend}`);
}
assert.ok(Number.isNaN(computeRocof([50,49.99,49.98,49.97]).maxPositive));
assert.ok(Number.isNaN(computeRocof([50,50.01,50.02,50.03]).maxNegative));
assert.equal(computeCrossCorrelation([1,2,3,4,5],[5,4,3,2,1],{maxLagSeconds:0,minimumPairCount:3}).classification,"anti-correlated-indicator");
const shared=computeCoherenceAndCrossPsd(tr,de,opt);
assert.deepEqual(shared.coherence,computeMagnitudeSquaredCoherence(tr,de,opt));
assert.deepEqual(shared.crossPsd,computeCrossPowerSpectralDensity(tr,de,opt));
const selectKpis=new Function("mergeSpectrogramRegions",fn("spectrogramSummaryKpis")+"\nreturn spectrogramSummaryKpis;")(x=>x);
const kpi=selectKpis({timeFrequencyRegions:[{peakPsd:-30,medianFrequencyHz:.12},{peakPsd:-20,medianFrequencyHz:.2}],peaksByTime:[{significant:true,timeSeconds:100},{significant:true,timeSeconds:3700},{significant:true,timeSeconds:3800}]});
assert.equal(kpi.strongest.medianFrequencyHz,.2);assert.equal(kpi.densest.start,3600);
const health=new Function("t",fn("sourceHealthState")+"\nreturn sourceHealthState;")(x=>x);
assert.equal(health({latestDate:"2026-12-01",delayDays:0,lastCheck:new Date(Date.now()-49*3600e3).toISOString()}).text,"healthCheckStale");
assert.equal(health({latestDate:"2026-12-01",delayDays:NaN,lastCheck:new Date().toISOString()}).className,"muted");
const v=new Float64Array(4).fill(50), times=Float64Array.from({length:4},(_,i)=>Date.parse("2026-12-01T20:59:58Z")+i*1000);
assert.deepEqual(computeDailyFrequencyTrend(v,times,{timeZone:"Europe/Istanbul"}).dailyStats.map(x=>x.date),["2026-12-01","2026-12-02"]);
console.log("post-merge analysis regressions ok");

const cacheState = {auto:{autoDataCache:new Map(),loadedDays:new Set()},tr:new Map(),de:new Map(),quality:[]};
for(let i=0;i<65;i++){const date=String(i);const series=new Float32Array(86400),quality={source:"tr",date};cacheState.auto.autoDataCache.set(date,{series,quality});cacheState.tr.set(date,series);cacheState.quality.push(quality);cacheState.auto.loadedDays.add("teias:"+date);}
const trim=new Function("state","loadingDates","STATE_TO_AUTO_SOURCE","isAutoLoaded",fn("trimAutoDataCache")+"\nreturn trimAutoDataCache;")(cacheState,new Map(),{tr:"teias",de:"netztransparenz"},()=>true);
trim();assert.equal(cacheState.auto.autoDataCache.size,64);assert.equal(cacheState.tr.has("0"),false);assert.equal(cacheState.tr.has("64"),true);
const valsById={analysisDateSelect:{value:"2026-12-05"},analysisDateMode:{value:"range"},analysisStartDate:{value:"2026-12-01"},analysisEndDate:{value:"2026-12-07"}};
const datesFor=new Function("$","reportDatesForAnalysisSource","reportDatesForCurrentMode","latestCommonDate","LIMITED_DATE_MODE_ANALYSES","SPECTRAL_DATE_MODE_ANALYSES","QUALITY_DATE_MODES","calendarSpan","addDays",fn("resolveAnalysisDates")+"\nreturn resolveAnalysisDates;")(id=>valsById[id],()=>["2026-12-02","2026-12-05"],()=>[],()=>null,new Set(["quality","stats","events","rocof"]),new Set(["psd","spectrogram"]),new Set(["single","range"]),x=>1+(Date.parse(x.at(-1))-Date.parse(x[0]))/86400000,(d,n)=>new Date(Date.parse(d)+86400000*n).toISOString().slice(0,10));
for(const type of ["quality","stats","events","rocof","psd","spectrogram","trend"]){const days=datesFor("tr",type);assert.equal(days.length,7);assert.equal(days[0],"2026-12-01");assert.equal(days.at(-1),"2026-12-07");}
assert.match(html,/needTr \? \[loadAutoDay\('teias'/);
assert.match(html,/if \(!needDe\) deDates\.clear\(\)/);
assert.match(html,/if \(analysisSource\) \{[\s\S]*?analysisOnly: true/);
console.log("cache and calendar regressions ok");

// Reproducing pre-fix engineering audit regressions:
assert.equal(typeof FrequencyAnalysisCore.computeCoherenceAndCrossPsd, "function", "FrequencyAnalysisCore must export computeCoherenceAndCrossPsd");
assert.match(html, /bandViolationMeta:\s*\{[\s\S]*?violationSeconds:\s*bandResult\.violationSeconds/, "bandViolationMeta must include violationSeconds");
assert.match(html, /first\('maximumCoherenceFrequency'\)/, "visibleAnalysisCards must read maximumCoherenceFrequency for coherence");

// Source health clock skew & severe delay precedence
assert.equal(health({latestDate:"2026-12-01",delayDays:0,lastCheck:new Date(Date.now()+5000).toISOString()}).className,"good","small negative clock skew must stay good");
assert.equal(health({latestDate:"2026-12-01",delayDays:0,lastCheck:new Date(Date.now()+2*3600e3).toISOString()}).className,"muted","large future timestamp must stay muted");
assert.equal(health({latestDate:"2026-12-01",delayDays:10,lastCheck:new Date(Date.now()-10*86400e3).toISOString()}).className,"bad","stale check must not downgrade >7d outage to warn");
assert.equal(health({latestDate:"2026-12-01",delayDays:5,lastCheck:new Date(Date.now()-5*86400e3).toISOString()}).className,"orange","stale check must not downgrade >3d outage to warn");

// Cross-correlation lag-aware common-mode vs delayed strong positive correlation
const corrSigA = Float64Array.from({length: 120}, (_, i) => 50 + 0.05 * Math.exp(-(((i - 60) / 6) ** 2)));
const corrSigDelayed = Float64Array.from({length: 120}, (_, i) => 50 + 0.05 * Math.exp(-(((i - 65) / 6) ** 2)));
const delayedCorr = computeCrossCorrelation(corrSigA, corrSigDelayed, { maxLagSeconds: 10, minimumPairCount: 60 });
assert.equal(delayedCorr.classification, "strong-positive-correlation");

// Trend partial/spillover day coverage must not report 100%
const spilloverTrend = computeDailyFrequencyTrend(v, times, { timeZone: "Europe/Istanbul", fullCalendarDayCoverage: true });
assert.ok(spilloverTrend.dailyStats[0].coverageRatio < 0.01, "partial day must not report 100% coverage");
assert.equal(spilloverTrend.dailyStats[0].status, "low_coverage");
assert.ok(Number.isNaN(spilloverTrend.dailyStats[0].stdDevHz) === false);

// Trend missing-day stdDev must be NaN (not 0)
const withMissingDay = computeDailyFrequencyTrend(
  Float64Array.from({length: 10}, (_, i) => (i < 5 ? 50 : NaN)),
  Float64Array.from({length: 10}, (_, i) => Date.parse(i < 5 ? "2026-12-01T12:00:00Z" : "2026-12-02T12:00:00Z") + i * 1000),
  { timeZone: "UTC", fullCalendarDayCoverage: true }
);
assert.ok(Number.isNaN(withMissingDay.dailyStats[1].stdDevHz), "empty day stdDev must be NaN");

// Resolve dates preserves calendar gaps in last7 and month modes
valsById.analysisDateMode.value = "last7";
assert.equal(datesFor("tr", "trend").length, 7, "last7 must preserve 7 calendar days");
valsById.analysisDateMode.value = "month";
valsById.analysisDateSelect.value = "2026-12-10";
assert.equal(datesFor("tr", "trend").length, 31, "month mode must preserve calendar days of month");

console.log("audit regression checks ok");
