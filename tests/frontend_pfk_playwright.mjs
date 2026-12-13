import assert from "node:assert/strict";
import { chromium } from "playwright";
const url=(process.env.APP_URL||"http://127.0.0.1:8080/frekans_rapor_v1.html").split("#")[0]+"#/analysis/pfk";
const browser=await chromium.launch({headless:true});
try {
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  const errors=[];page.on("pageerror",err=>errors.push(err.message));
  await page.goto(url,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>window.GridFreqPfk&&window.echarts&&document.querySelector("#pfkControls"));
  const actual=await page.evaluate(async()=>{
    // Controlled full source days, with different TR and CE periods.
    state.dataMode="manual";
    state.tr.set("2026-03-29",new Float32Array(86400).fill(49.995));
    state.de.set("2026-03-29",new Float32Array(82800).fill(49.9));
    state.auto.loadedDays.delete("teias:2026-03-29");
    state.auto.loadedDays.delete("netztransparenz:2026-03-29");
    const setup=(mode,source)=>{
      document.querySelector("#analysisTypeSelect").value="pfk";
      document.querySelector("#analysisSourceSelect").value=source;
      document.querySelector("#pfkMode").value=mode;
      updateAnalysisAvailability();
      document.querySelector("#analysisDateMode").value="single";
      document.querySelector("#analysisDateSelect").value="2026-03-29";
    };
    setup("bess","both");await runAnalysisLab();
    const b=state.analysis.lastResult;
    if(b?.type!=="pfk")throw Error("BESS replay failed: "+document.querySelector("#analysisStatus")?.textContent);
    const first={tr:b.pfkRuns[0].run.summary,de:b.pfkRuns[1].run.summary,ceHours:b.pfkRuns[1].run.hours.length,cards:document.querySelectorAll("#analysisResultCards .analysis-result-card").length,axes:state.oscillationChart.getOption().yAxis.length};
    setLanguage("en");
    const translated=state.analysis.lastResult.title.includes("Simulation");
    setup("classic","tr");await runAnalysisLab();
    const c=state.analysis.lastResult;
    if(c?.type!=="pfk")throw Error("Conventional replay failed: "+document.querySelector("#analysisStatus")?.textContent);
    return {first,translated,classic:c.pfkRuns[0].run.summary,deadband:c.pfkOptions.deadbandMhz,classicColumns:c.tableColumns.map(x=>x.key),classicAxes:state.oscillationChart.getOption().yAxis.length};
  });
  assert.equal(actual.first.tr.expected,86400);
  assert.equal(actual.first.tr.demand,0);
  assert.equal(actual.first.de.expected,82800);
  assert.equal(actual.first.ceHours,23);
  assert.equal(actual.first.cards,4);
  assert.equal(actual.first.axes,3);
  assert.ok(actual.translated);
  assert.equal(actual.deadband,0);
  assert.ok(actual.classic.demand>0);
  assert.ok(!actual.classicColumns.includes("startSoc"));
  assert.equal(actual.classicAxes,2);
  assert.deepEqual(errors,[]);
  await page.setViewportSize({width:390,height:844});
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+2));
  console.log("PFK targeted browser acceptance passed");
} finally {await browser.close();}
