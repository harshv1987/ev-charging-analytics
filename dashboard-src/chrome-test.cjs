const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const path = require('node:path');
(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const p = await browser.newPage({viewport:{width:1440,height:980}});
    const errors = [];
    p.on('pageerror', e => errors.push(e.message));
    const live = process.argv.includes('--live');
    const url = live ? 'https://harshv1987.github.io/ev-charging-analytics/' : pathToFileURL(path.resolve('dashboard/index.html')).href;
    const response = await p.goto(url);
    if (live) assert.equal(response.status(),200);
    const data = JSON.parse(await p.textContent('#data'));
    const pick = (id,value) => p.selectOption('#'+id,String(value));
    const show = page => p.click('[data-page="'+page+'"]');
    const num = (n,d=0) => n==null?'—':Number(n).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
    const cards = () => p.locator('#kpis .num').allTextContents();
    const options = id => p.locator('#'+id+' option').evaluateAll(opts=>opts.map(o=>o.value));
    const sites = await options('site');
    const currencies = await options('currency');
    for (const year of await options('year')) {
      await pick('year',year);
      for (const site of sites) {
        await pick('site',site);
        const r = data.annual.find(x=>x.year==year && x.scope_key===site);
        const k = await cards();
        assert.equal(k[0],num(r?.starts));
        assert.equal(k[1],r?.energy_kwh==null?'—':num(r.energy_kwh,1)+' kWh');
        assert.equal(k[2],r?.reported_seconds==null?'—':num(r.reported_seconds/r.reported_n/60,1)+' min');
        for (const currency of currencies) {
          await pick('currency',currency);
          const fee = data.fees.find(x=>x.year==year && x.scope_key===site && x.currency===currency);
          assert.equal((await cards())[3],num(fee?.recorded_fee,2));
        }
      }
    }
    await p.click('#reset');
    const first = p.locator('#rank button').first();
    const site = await first.getAttribute('data-site');
    await first.click();
    assert.equal(await p.inputValue('#site'),site);
    await p.click('[data-metric=energy_kwh]');
    assert.match(await p.textContent('#monthCaption'),/energy/);
    await p.click('#reset');
    assert.equal((await cards())[0],'47,731');
    assert.equal(await p.getAttribute('[data-metric=starts]','aria-pressed'),'true');
    for(const [page,count] of Object.entries({overview:2,patterns:3,gap:1,quality:0})) {
      await show(page);
      const charts=p.locator('canvas:visible');
      assert.equal(await charts.count(),count);
      for(const c of await charts.all()){
        await c.hover();
        assert.ok(await c.getAttribute('aria-label'));
        assert.ok(await c.evaluate(el=>el.nextElementSibling.offsetWidth>0));
      }
      await p.mouse.move(1,1);
      if (count) {
        const chart = charts.first();
        await chart.press('ArrowRight');
        assert.ok(await chart.evaluate(el=>el.nextElementSibling.offsetWidth>0));
        await chart.press('Escape');
        assert.ok(await chart.evaluate(el=>el.nextElementSibling.offsetWidth===0));
        await chart.blur();
      }
      if (!live) await p.screenshot({path:'docs/screenshots/'+page+'.png',fullPage:true});
      if(page==='gap') for(const t of await options('threshold')){
        await pick('threshold',t);
        const counts=await p.locator('#gapStats tbody tr td:nth-child(4)').allTextContents();
        assert.deepEqual(counts,data.gap.ports.map(port=>num(port.thresholds.find(x=>x.threshold_minutes==t).accommodating_pairs)));
      }
      if(page==='quality') for(const year of await options('qualityYear')){
        await pick('qualityYear',year);
        assert.deepEqual(await p.locator('#qualityTable tbody tr td:nth-child(3)').allTextContents(),data.quality.filter(x=>x.period===year).map(x=>num(x.eligible)));
      }
    }
    for(const width of [320,390,768,1024]){
      await p.setViewportSize({width,height:840});
      for(const page of ['overview','patterns','gap','quality']){
        await show(page);
        assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),page+' '+width);
      }
    }
    assert.deepEqual(errors,[]);
    console.log('Chrome',browser.version(),sites.length,'scopes',currencies.length,'currencies. All checks passed.');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1});
