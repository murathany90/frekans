import assert from "node:assert/strict";
import { chromium } from "playwright";
const url=(process.env.APP_URL||"http://127.0.0.1:8080/frekans_rapor_v1.html").split("#")[0]+"#/analysis/pfk";
const browser=await chromium.launch({headless:true});
try {
 const page=await browser.newPage({viewport:{width:1280,height:900}});
 const errors=[];page.on("pageerror",e=>errors.push(e.message));
 await page.goto(url,{waitUntil:"domcontentloaded"});
 await page.waitForFunction(()=>window.GridFreqPfk&&window.echarts&&state.auto.manifest&&sourceReportDates("tr").length,{},{timeout:60000});
 const results=await page.evaluate(async()=>{
   const dates=sourceReportDates("tr");
   const end=dates.includes("2026-12-08")?"2026-12-08":dates.at(-1);
   const start=addDays(end,-29);
   const set=(id,v)=>document.querySelector("#"+id).value=String(v);
   set("analysisTypeSelect","pfk");set("analysisSourceSelect","tr");set("pfkMode","bess");
   updateAnalysisAvailability();set("pfkMw",50);set("pfkCapacity",100);set("pfkReserve",20);set("pfkSoc",50);set("pfkRecoveryMode","deadband");
   const execute=async(mode,from,to)=>{
     set("analysisDateMode",mode);set("analysisDateSelect",to);set("analysisStartDate",from);set("analysisEndDate",to);
     const t0=performance.now();await runAnalysisLab();const elapsed=performance.now()-t0;
     const r=state.analysis.lastResult;if(r?.type!=="pfk")throw Error(document.querySelector("#analysisStatus").textContent);
     const a=r.pfkRuns[0].run;
     return {elapsed,days:a.days.length,summary:a.summary,capacity:a.capacityCheck,hours:a.hours.length,reportRows:(reportTableHtml(r).match(/<tr>/g)||[]).length};
   };
   const day=await execute("single",end,end);
   const range=await execute("range",start,end);
   const warm=await execute("range",start,end);
   return {start,end,day,range,warm};
 });
 assert.equal(results.day.days,1);
 assert.ok(results.day.summary.measured>0);
 assert.ok(Math.abs(results.day.summary.energyBalanceError)<1e-6);
 assert.equal(results.day.capacity.met,true);
 assert.equal(results.range.days,30);
 assert.equal(results.range.hours,720);
 assert.ok(results.range.summary.measured>0);
 assert.ok(Math.abs(results.range.summary.energyBalanceError)<1e-6);
 assert.equal(results.range.summary.measured,results.warm.summary.measured);
 assert.ok(results.range.reportRows>=720);
 assert.deepEqual(errors,[]);
 console.log(JSON.stringify({start:results.start,end:results.end,dayMs:results.day.elapsed,rangeMs:results.range.elapsed,warmMs:results.warm.elapsed,coverage:results.range.summary.coverage,simulationCoverage:results.range.summary.simulationCoverage,readiness:results.range.summary.readyRatio,energyBalanceError:results.range.summary.energyBalanceError},null,2));
}finally{await browser.close();}
