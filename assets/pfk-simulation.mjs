// Historical frequency replay; independent engineering model, not certification.
export function normalizePfkOptions(o = {}) {
  const mode = o.mode === "classic" ? "classic" : "bess";
  const number = (key, fallback, min, max) => {
    const raw = o[key] ?? fallback;
    const v = typeof raw === "string" && !raw.trim() ? NaN : Number(raw);
    if (!Number.isFinite(v) || v < min || v > max) throw new RangeError("Invalid PFK parameter: " + key);
    return v;
  };
  const mw = number("mw",50,0.000001,1000000);
  const reserve = number("reserve",20,0.000001,mw);
  const deadbandMhz = mode === "classic" ? 0 : number("deadbandMhz", 10, 0, 199);
  const tau = number("tau",7.5,0,3600);
  const capacity = mode==="bess" ? number("capacity",100,0.000001,10000000) : null;
  const socMin = mode==="bess" ? number("socMin",5,0,100) : null;
  const socMax = mode==="bess" ? number("socMax",95,socMin,100) : null;
  if(mode==="bess" && socMax<=socMin) throw new RangeError("Invalid SOC bounds");
  const soc = mode==="bess" ? number("soc",50,socMin,socMax) : null;
  const pmin = mode==="classic" ? number("pmin",0,0,mw) : -mw;
  const base = mode==="classic" ? number("base",mw/2,pmin,mw) : 0;
  const etaCharge = mode==="bess" ? number("etaCharge",1,0.000001,1) : 1;
  const etaDischarge = mode==="bess" ? number("etaDischarge",1,0.000001,1) : 1;
  return {mode,mw,reserve,capacity,soc,socMin,socMax,pmin,base,etaCharge,etaDischarge,deadbandMhz,tau,kpr:reserve/.2,droopPct:100*mw/(50*(reserve/.2)),dt:1};
}
export function computePfkSimulation(frequency, options={}, days=[]) {
  const p=normalizePfkOptions(options), n=frequency.length;
  if(!n || n>31*90000) throw new RangeError("PFK replay: select 1–31 days");
  if(!days.length) days=[{date:"",length:n,startEpochMs:0}];
  if(days.reduce((s,d)=>s+d.length,0)!==n || days.some(d=>!Number.isInteger(d.length)||d.length<=0)) throw new RangeError("Invalid PFK day lengths");
  const bess=p.mode==="bess", alpha=p.tau===0?1:Math.min(1,1/p.tau);
  const retain=options.summaryOnly!==true;
  const requested=retain?new Float32Array(n).fill(NaN):null, delivered=retain?new Float32Array(n).fill(NaN):null, socSeries=bess&&retain?new Float32Array(n).fill(NaN):null;
  let reference=0, energy=bess?p.capacity*p.soc/100:0, initialEnergy=energy, known=true, measured=0, simulated=0, demand=0, served=0, upDemand=0, downDemand=0, upServed=0, downServed=0, charge=0, discharge=0, loss=0, limited=0, violations=0, minSoc=bess?p.soc:NaN, maxSoc=minSoc, maxShortfall=0, cursor=0, energyEnough=0, assessedHours=0;
  const hours=[];
  for(const day of days){
    for(let h=0;h<day.length;h+=3600){
      const start=cursor+h, end=Math.min(cursor+day.length,start+3600), count=end-start;
      const startSoc=bess&&known?energy/p.capacity*100:NaN;
      let hourValid=0,hourSim=0,hourDemand=0,hourServed=0,hourLimited=0,hourViolation=0,w=0,wMin=0,wMax=0;
      let hourUp=0,hourDown=0;
      for(let i=start;i<end;i++){
        const f=frequency[i];
        if(!Number.isFinite(f)){
          reference=0;
          if(bess) known=false;
          continue;
        }
        measured++;hourValid++;
        const df=Math.max(-.2,Math.min(.2,50-f));
        const inBand=Math.abs(50-f)<=p.deadbandMhz/1000+1e-10;
        const target=inBand?0:p.kpr*df;
        reference=inBand&&bess?0:reference+alpha*(target-reference);
        // The reference replay starts at zero, like the supplied BESS example.
        if(i===0) reference=0;
        if(retain) requested[i]=reference;
        const requestedEnergy=reference>=0?reference/p.etaDischarge/3600:reference*p.etaCharge/3600;
        w+=requestedEnergy;wMin=Math.min(wMin,w);wMax=Math.max(wMax,w);
        if(!known) continue;
        const low=bess?Math.min(0,Math.max(-p.mw,-(p.capacity*p.socMax/100-energy)*3600/p.etaCharge)):p.pmin-p.base;
        const high=bess?Math.max(0,Math.min(p.mw,(energy-p.capacity*p.socMin/100)*3600*p.etaDischarge)):p.mw-p.base;
        const actual=Math.max(low,Math.min(high,reference));
        if(retain) delivered[i]=actual;
        simulated++;hourSim++;
        const req=Math.abs(reference)/3600;
        const match=Math.sign(reference)===Math.sign(actual)?Math.min(Math.abs(actual),Math.abs(reference))/3600:0;
        demand+=req;served+=match;hourDemand+=req;hourServed+=match;
        if(reference>0){upDemand+=req;upServed+=match;hourUp+=req;}else if(reference<0){downDemand+=req;downServed+=match;hourDown+=req;}
        const diff=Math.abs(reference-actual);
        maxShortfall=Math.max(maxShortfall,diff);
        if(diff>1e-7){limited++;hourLimited++;}
        const lowTol=p.reserve*(bess&&f>50.01?.2:.1), highTol=p.reserve*(bess&&f<49.99?.2:.1);
        // Conventional tolerance is an engineering comparison only, not an official verdict.
        if(actual<reference-lowTol-1e-8||actual>reference+highTol+1e-8){violations++;hourViolation++;}
        if(actual>=0){discharge+=actual/3600;loss+=actual*(1/p.etaDischarge-1)/3600;}
        else {charge-=actual/3600;loss+=(-actual)*(1-p.etaCharge)/3600;}
        if(bess){
          energy+=actual>=0?-actual/p.etaDischarge/3600:-actual*p.etaCharge/3600;
          const s=energy/p.capacity*100;if(socSeries) socSeries[i]=s;minSoc=Math.min(minSoc,s);maxSoc=Math.max(maxSoc,s);
        }
      }
      const minRequired=bess&&hourValid===count?p.socMin+100*wMax/p.capacity:NaN;
      const maxRequired=bess&&hourValid===count?p.socMax+100*wMin/p.capacity:NaN;
      const enough=bess&&hourSim===count&&Number.isFinite(startSoc)?startSoc>=minRequired-1e-8&&startSoc<=maxRequired+1e-8:null;
      if(enough!==null){assessedHours++;if(enough)energyEnough++;}
      hours.push({date:day.date,startSecond:start,endSecond:end,startEpochMs:day.startEpochMs+h*1000,coverage:hourValid/count,simCoverage:hourSim/count,startSoc,minRequired,maxRequired,endSoc:bess&&known?energy/p.capacity*100:NaN,energyEnough:enough,demand:hourDemand,served:hourServed,upDemand:hourUp,downDemand:hourDown,shortfall:Math.max(0,hourDemand-hourServed),limitedSeconds:hourLimited,violationSeconds:hourViolation});
    }
    cursor+=day.length;
  }
  const ratio=(a,b)=>b>1e-12?a/b:NaN;
  return {params:p,days,hours,frequency,requested,delivered,socSeries,summary:{expected:n,measured,simulated,coverage:measured/n,simulationCoverage:simulated/n,reserveRatio:ratio(served,demand),upRatio:ratio(upServed,upDemand),downRatio:ratio(downServed,downDemand),demand,served,upDemand,downDemand,shortfall:Math.max(0,demand-served),charge,discharge,loss,limited,violations,minSoc,maxSoc,endSoc:bess&&known?energy/p.capacity*100:NaN,energyEnough,assessedHours,maxShortfall,energyBalanceError:bess?energy-initialEnergy-charge*p.etaCharge+discharge/p.etaDischarge:NaN,efc:bess?(charge*p.etaCharge+discharge/p.etaDischarge)/(2*p.capacity):NaN,staticEnergyRatio:bess?p.capacity/p.reserve:NaN,upHeadroom:p.mw-p.base,downHeadroom:p.base-p.pmin,complete:simulated===n}};
}
// A bounded grid search, not a continuous optimizer or a prequalification test.
export function computePfkReplay(frequency,options={},days=[]) {
  const result=computePfkSimulation(frequency,options,days);
  if(options.scan===true && result.params.mode==="bess"){
    const p=result.params;
    const candidates=[...new Set([p.mw*.25,p.mw*.5,p.mw*.75,p.mw,p.reserve].map(x=>Math.round(x*1e6)/1e6))].filter(x=>x>0&&x<=p.mw).sort((a,b)=>a-b);
    const rows=candidates.map(reserve=>{
      const s=reserve===p.reserve?result.summary:computePfkSimulation(frequency,{...options,reserve,summaryOnly:true},days).summary;
      return {reserve,ratio:s.reserveRatio,shortfall:s.shortfall,simulationCoverage:s.simulationCoverage,complete:s.complete,met:s.complete&&Number.isFinite(s.reserveRatio)&&s.shortfall<=1e-8};
    });
    result.scan={rows,bestTestedMw:rows.filter(x=>x.met).at(-1)?.reserve??null};
  }
  return result;
}
if(typeof window!=="undefined") window.GridFreqPfk={normalizePfkOptions,computePfkSimulation,computePfkReplay};
