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
  const recoveryMode=mode==="bess"&&["deadband","combined"].includes(o.recoveryMode)?o.recoveryMode:"off";
  const targetSoc=mode==="bess"?number("targetSoc",50,socMin,socMax):null;
  const targetTolerance=mode==="bess"?number("targetTolerance",1,0,100):null;
  return {recoveryMode,targetSoc,targetTolerance,mode,mw,reserve,capacity,soc,socMin,socMax,pmin,base,etaCharge,etaDischarge,deadbandMhz,tau,kpr:reserve/.2,droopPct:100*mw/(50*(reserve/.2)),dt:1};
}
// 15-minute capability assuming recovery can be interrupted and zero base power.
export function pfkReadiness(p,energy) {
  if(p.mode!=="bess"||!Number.isFinite(energy)) return {up:NaN,down:NaN};
  return {up:Math.min(p.mw,Math.max(0,(energy-p.capacity*p.socMin/100)*p.etaDischarge/.25)),down:Math.min(p.mw,Math.max(0,(p.capacity*p.socMax/100-energy)/(.25*p.etaCharge)))};
}
export function pfkCapacityCheck(p) {
  if(p.mode!=="bess") return null;
  const usableDc=p.capacity*(p.socMax-p.socMin)/100, usableAc=usableDc*p.etaDischarge, required=1.25*p.reserve;
  return {nominalRatio:p.capacity/p.reserve,usableDc,usableAc,required,usableRatio:usableAc/p.reserve,maxReserve:Math.min(p.mw,usableAc/1.25),met:usableAc+1e-9>=required};
}
export function pfkHourStatus(seconds,valid,violations,energyEnough,bess) {
  if(seconds!==3600||valid!==seconds) return "unknown";
  if(!bess) return violations?"outside":"within";
  if(energyEnough===false||violations>=1800) return "notParticipated";
  return violations<=360?"provided":"notProvided";
}
export function computePfkSimulation(frequency, options={}, days=[]) {
  const p=normalizePfkOptions(options), n=frequency.length;
  if(!n || n>31*90000) throw new RangeError("PFK replay: select 1–31 days");
  if(!days.length) days=[{date:"",length:n,startEpochMs:0}];
  if(days.reduce((s,d)=>s+d.length,0)!==n || days.some(d=>!Number.isInteger(d.length)||d.length<=0)) throw new RangeError("Invalid PFK day lengths");
  const bess=p.mode==="bess", alpha=p.tau===0?1:Math.min(1,1/p.tau);
  const retain=options.summaryOnly!==true;
  const requested=retain?new Float32Array(n).fill(NaN):null, delivered=retain?new Float32Array(n).fill(NaN):null, socSeries=bess&&retain?new Float32Array(n).fill(NaN):null;
  const make=()=>retain&&bess?new Float32Array(n).fill(NaN):null;
  const recovery=make(), net=make(), readyUp=make(), readyDown=make(), flags=retain?new Uint8Array(n):null;
  const capacityCheck=pfkCapacityCheck(p);
  let readySeconds=0,upReadySeconds=0,downReadySeconds=0,minReadyUp=Infinity,minReadyDown=Infinity,recoveryCharge=0,recoveryDischarge=0;
  let reference=0, energy=bess?p.capacity*p.soc/100:0, initialEnergy=energy, known=true, measured=0, simulated=0, demand=0, served=0, upDemand=0, downDemand=0, upServed=0, downServed=0, charge=0, discharge=0, loss=0, limited=0, violations=0, minSoc=bess?p.soc:NaN, maxSoc=minSoc, maxShortfall=0, cursor=0, energyEnough=0, assessedHours=0;
  const hours=[];
  for(const day of days){
    for(let h=0;h<day.length;h+=3600){
      const start=cursor+h, end=Math.min(cursor+day.length,start+3600), count=end-start;
      const startSoc=bess&&known?energy/p.capacity*100:NaN;
      let hourValid=0,hourSim=0,hourDemand=0,hourServed=0,hourLimited=0,hourViolation=0,w=0,wMin=0,wMax=0;
      let hourUp=0,hourDown=0,hourReady=0,hourUpReady=0,hourDownReady=0,hourMinUp=Infinity,hourMinDown=Infinity;
      const startReady=bess&&known?pfkReadiness(p,energy):{up:NaN,down:NaN};
      for(let i=start;i<end;i++){
        const f=frequency[i];
        if(!Number.isFinite(f)){
          reference=0;
          if(flags)flags[i]=1;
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
        if(!known){if(flags)flags[i]=2;continue;}
        if(bess){
          const r=pfkReadiness(p,energy),u=r.up+1e-8>=p.reserve,d=r.down+1e-8>=p.reserve;
          if(retain){readyUp[i]=r.up;readyDown[i]=r.down;}
          minReadyUp=Math.min(minReadyUp,r.up);minReadyDown=Math.min(minReadyDown,r.down);hourMinUp=Math.min(hourMinUp,r.up);hourMinDown=Math.min(hourMinDown,r.down);
          if(u){upReadySeconds++;hourUpReady++;}if(d){downReadySeconds++;hourDownReady++;}if(u&&d){readySeconds++;hourReady++;}
        }
        const low=bess?Math.min(0,Math.max(-p.mw,-(p.capacity*p.socMax/100-energy)*3600/p.etaCharge)):p.pmin-p.base;
        const high=bess?Math.max(0,Math.min(p.mw,(energy-p.capacity*p.socMin/100)*3600*p.etaDischarge)):p.mw-p.base;
        const actual=Math.max(low,Math.min(high,reference));
        if(retain) delivered[i]=actual;
        let adjustment=0;
        if(bess&&p.recoveryMode!=="off"){
          const targetE=p.capacity*p.targetSoc/100, tolE=p.capacity*p.targetTolerance/100;
          // Determine the energy after primary power, without double-counting efficiency.
          const afterPrimary=energy+(actual>=0?-actual/p.etaDischarge:-actual*p.etaCharge)/3600;
          const direction=afterPrimary<targetE-tolE?-1:afterPrimary>targetE+tolE?1:0;
          const allowed=inBand?.1:p.recoveryMode==="combined"&&direction===Math.sign(50-f)&&direction===Math.sign(actual)?.2:0;
          if(direction&&allowed){
            const targetNet=direction>0?(energy-targetE)*3600*p.etaDischarge:-(targetE-energy)*3600/p.etaCharge;
            // Do not replace primary power; only same-direction recovery (or deadband zero).
            const desired=direction>0?Math.max(0,targetNet-actual):Math.min(0,targetNet-actual);
            adjustment=direction>0?Math.max(0,Math.min(p.reserve*allowed,desired,high-actual)):Math.min(0,Math.max(-p.reserve*allowed,desired,low-actual));
            if(adjustment>=0)recoveryDischarge+=adjustment/3600;else recoveryCharge-=adjustment/3600;
          }
        }
        const netPower=actual+adjustment;
        if(bess&&retain){recovery[i]=adjustment;net[i]=netPower;}
        if(flags&&Math.abs(reference-actual)>1e-7) flags[i]|=4;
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
        if(netPower<reference-lowTol-1e-8||netPower>reference+highTol+1e-8){violations++;hourViolation++;}
        if(netPower>=0){discharge+=netPower/3600;loss+=netPower*(1/p.etaDischarge-1)/3600;}
        else {charge-=netPower/3600;loss+=(-netPower)*(1-p.etaCharge)/3600;}
        if(bess){
          energy+=netPower>=0?-netPower/p.etaDischarge/3600:-netPower*p.etaCharge/3600;
          const s=energy/p.capacity*100;if(socSeries) socSeries[i]=s;minSoc=Math.min(minSoc,s);maxSoc=Math.max(maxSoc,s);
        }
      }
      const minRequired=bess&&hourValid===count?p.socMin+100*wMax/p.capacity:NaN;
      const maxRequired=bess&&hourValid===count?p.socMax+100*wMin/p.capacity:NaN;
      const enough=bess&&hourSim===count&&Number.isFinite(startSoc)?startSoc>=minRequired-1e-8&&startSoc<=maxRequired+1e-8:null;
      if(enough!==null){assessedHours++;if(enough)energyEnough++;}
      hours.push({status:pfkHourStatus(count,hourSim,hourViolation,enough,bess),readySeconds:hourReady,upReadySeconds:hourUpReady,downReadySeconds:hourDownReady,startReadyUp:startReady.up,startReadyDown:startReady.down,minReadyUp:Number.isFinite(hourMinUp)?hourMinUp:NaN,minReadyDown:Number.isFinite(hourMinDown)?hourMinDown:NaN,readyRatio:bess&&hourSim?hourReady/hourSim:NaN,date:day.date,startSecond:start,endSecond:end,startEpochMs:day.startEpochMs+h*1000,coverage:hourValid/count,simCoverage:hourSim/count,startSoc,minRequired,maxRequired,endSoc:bess&&known?energy/p.capacity*100:NaN,energyEnough:enough,demand:hourDemand,served:hourServed,upDemand:hourUp,downDemand:hourDown,shortfall:Math.max(0,hourDemand-hourServed),limitedSeconds:hourLimited,violationSeconds:hourViolation});
    }
    cursor+=day.length;
  }
  const ratio=(a,b)=>b>1e-12?a/b:NaN;
  return {params:p,days,hours,frequency,requested,delivered,socSeries,recovery,net,readyUp,readyDown,flags,capacityCheck,summary:{readySeconds,upReadySeconds,downReadySeconds,readyRatio:bess&&simulated?readySeconds/simulated:NaN,upReadyRatio:bess&&simulated?upReadySeconds/simulated:NaN,downReadyRatio:bess&&simulated?downReadySeconds/simulated:NaN,minReadyUp:Number.isFinite(minReadyUp)?minReadyUp:NaN,minReadyDown:Number.isFinite(minReadyDown)?minReadyDown:NaN,recoveryCharge,recoveryDischarge,expected:n,measured,simulated,coverage:measured/n,simulationCoverage:simulated/n,reserveRatio:ratio(served,demand),upRatio:ratio(upServed,upDemand),downRatio:ratio(downServed,downDemand),demand,served,upDemand,downDemand,shortfall:Math.max(0,demand-served),charge,discharge,loss,limited,violations,minSoc,maxSoc,endSoc:bess&&known?energy/p.capacity*100:NaN,energyEnough,assessedHours,maxShortfall,energyBalanceError:bess?energy-initialEnergy-charge*p.etaCharge+discharge/p.etaDischarge:NaN,efc:bess?(charge*p.etaCharge+discharge/p.etaDischarge)/(2*p.capacity):NaN,staticEnergyRatio:bess?p.capacity/p.reserve:NaN,upHeadroom:p.mw-p.base,downHeadroom:p.base-p.pmin,complete:simulated===n}};
}
// A bounded grid search, not a continuous optimizer or a prequalification test.
export function computePfkReplay(frequency,options={},days=[]) {
  const result=computePfkSimulation(frequency,options,days);
  if(options.scan===true && result.params.mode==="bess"){
    const p=result.params;
    const candidates=[...new Set([p.mw*.25,p.mw*.5,p.mw*.75,p.mw,p.reserve].map(x=>Math.round(x*1e6)/1e6))].filter(x=>x>0&&x<=p.mw).sort((a,b)=>a-b);
    const rows=candidates.map(reserve=>{
      const s=reserve===p.reserve?result.summary:computePfkSimulation(frequency,{...options,reserve,summaryOnly:true},days).summary;
      const capacity=pfkCapacityCheck({...p,reserve});
      const met=s.complete&&Number.isFinite(s.reserveRatio)&&s.shortfall<=1e-8;
      return {reserve,ratio:s.reserveRatio,shortfall:s.shortfall,simulationCoverage:s.simulationCoverage,complete:s.complete,met,capacityMet:capacity.met,usableRatio:capacity.usableRatio,readyRatio:s.readyRatio,allMet:met&&capacity.met&&s.readyRatio===1};
    });
    result.scan={rows,bestTestedMw:rows.filter(x=>x.met).at(-1)?.reserve??null,bestAllTestedMw:rows.filter(x=>x.allMet).at(-1)?.reserve??null};
  }
  return result;
}
if(typeof window!=="undefined") window.GridFreqPfk={normalizePfkOptions,computePfkSimulation,computePfkReplay,pfkCapacityCheck,pfkReadiness,pfkHourStatus};
