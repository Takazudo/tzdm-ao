import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const records = JSON.parse(readFileSync('circuit/publication/selection.json','utf8')).expect.records;
assert(records > 0);

// Interactive 3D viewers: published models, lazy loading, verified hashes, presets, toggles and fallbacks.
const viewers = JSON.parse(readFileSync('circuit/publication/viewers.json','utf8')).variants;
const isModel = (url) => /\/viewer\/.*\.glb$/.test(new URL(url).pathname);
async function viewerState(scope, states) {
  await scope.locator('#stage').evaluate((stage,states)=>new Promise((resolve,reject)=>{
    const t0=Date.now();
    (function poll(){ if (states.includes(stage.dataset.state)) resolve(); else if (Date.now()-t0>45000) reject(new Error('viewer state '+stage.dataset.state)); else setTimeout(poll,50); })();
  }),states);
  return scope.locator('#stage').evaluate((stage)=>({...stage.dataset}));
}
// Waits for the next drawn frame, then fingerprints the canvas: share of drawn pixels and a pixel hash.
async function snap(scope, action) {
  const before = await scope.locator('#stage').getAttribute('data-frame');
  await action();
  return scope.locator('#stage').evaluate((stage,before)=>new Promise((resolve,reject)=>{
    const t0=Date.now();
    (function poll(){
      if (stage.dataset.frame===before) { if (Date.now()-t0>10000) reject(new Error('no new frame')); else return setTimeout(poll,30); }
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        if (stage.dataset.frame===before) return poll();
        const source = stage.querySelector('canvas');
        const c = document.createElement('canvas'); c.width = 200; c.height = 150;
        const g = c.getContext('2d'); g.drawImage(source,0,0,200,150);
        const px = g.getImageData(0,0,200,150).data;
        let drawn = 0, hash = 2166136261;
        for (let i = 0; i < px.length; i += 4) { if (px[i+3] > 8) drawn++; hash = Math.imul(hash ^ (px[i]+px[i+1]*3+px[i+2]*7+px[i+3]*11), 16777619) >>> 0; }
        resolve({drawn: drawn/(px.length/4), hash, view: stage.dataset.preset});
      }));
    })();
  }),before);
}
async function exerciseViewer(scope, label) {
  const state = await viewerState(scope,['ready','error','fallback']);
  assert.equal(state.state,'ready',label+' '+JSON.stringify(state)+' '+await scope.locator('#error').textContent());
  const iso = await snap(scope,()=>scope.locator("button[data-view=iso]").click());
  assert(iso.drawn > 0.02, label+' canvas is blank');
  const seen = new Set([iso.hash]);
  for (const view of ['front','back','side']) {
    const shot = await snap(scope,()=>scope.locator(`button[data-view=${view}]`).click());
    assert.equal(shot.view,view);
    assert(shot.drawn > 0.001, label+' '+view+' blank');
    assert(!seen.has(shot.hash), label+' preset '+view+' did not change the view');
    seen.add(shot.hash);
  }
  assert.equal(await scope.locator("button[data-view=side]").getAttribute('aria-pressed'),'true');
  const panel = scope.locator('[data-part=panel]');
  const hidden = await snap(scope,()=>panel.uncheck());
  assert(!seen.has(hidden.hash), label+' hiding the panel changed nothing');
  const exploded = await snap(scope,()=>scope.locator('#explode').check());
  assert.equal(await scope.locator('#stage').getAttribute('data-exploded'),'true');
  await scope.locator('#stage').focus();
  const turned = await snap(scope,()=>scope.locator('#stage').press('ArrowLeft'));
  assert.notEqual(turned.hash,exploded.hash,label+' keyboard rotation');
  const reset = await snap(scope,()=>scope.locator('#reset').click());
  assert.equal(reset.view,'iso');
  assert.equal(reset.hash,iso.hash,label+' reset did not restore the initial view');
  assert(await panel.isChecked());
  assert.equal(await scope.locator('#explode').isChecked(),false);
  const keyed = await snap(scope,()=>scope.locator('#stage').press('f'));
  assert.equal(keyed.view,'front');
  const back = await snap(scope,()=>scope.locator('#stage').press('0'));
  assert.equal(back.hash,iso.hash,label+' keyboard reset');
  return iso;
}

const origin = process.argv[2] || 'http://127.0.0.1:8881';
const baseline = process.argv[3];
const out = 'visual-results';
mkdirSync(out, {recursive:true});
const browser = await chromium.launch({executablePath:process.env.CHROMIUM, args:['--enable-unsafe-swiftshader','--use-angle=swiftshader','--ignore-gpu-blocklist']});
const report = [];
try {
  for (const path of ['/docs/claude/', '/files/private', '/missing', '/assets/component-previews/models/no.glb', '/viewer/tzdm-ao-1u/stray.glb', '/viewer/tzdm-ao-3u/tzdm-ao-3u-card.glb']) {
    assert.equal((await fetch(origin+path)).status,404,path);
  }
  for (const width of [390,1440]) for (const colorScheme of ['light','dark']) {
    const page = await browser.newPage({viewport:{width,height:width===390?844:900},colorScheme,locale:'en'});
    page.setDefaultTimeout(5000);
    const modelRequests = [];
    page.on('request', (request) => { if (isModel(request.url()) || request.url().endsWith('/viewer/scene.js')) modelRequests.push(request.url()); });
    async function capture(host,path,label) {
      const response = await page.goto(host+path,{waitUntil:'networkidle'});
      assert.equal(response.status(),200);
      assert.equal(new URL(page.url()).pathname,path);
      if (path.startsWith('/viewer/')) await viewerState(page,['ready']);
      const data = await page.evaluate(() => {
        const h = document.querySelector('h1');
        const style = getComputedStyle(h);
        const box = h.getBoundingClientRect();
        return {theme:document.documentElement.dataset.theme, title:h.innerText,
          font:style.fontSize,line:style.lineHeight,spacing:style.marginBottom,
          box:[box.x,box.y,box.width,box.height], overflow:document.documentElement.scrollWidth-innerWidth,
          clipped:[...document.querySelectorAll('article h1,article h2,article p,article td,article th')].filter(el=>el.clientWidth>1 && el.scrollWidth>el.clientWidth+1).length,
          images:[...document.images].filter(i=>i.width && Math.abs(i.width/i.height-i.naturalWidth/i.naturalHeight)>.05).length};
      });
      const key = label+'-'+width+'-'+colorScheme;
      report.push({key,path,...data});
      writeFileSync(out+'/report.json',JSON.stringify(report,null,2));
      await page.screenshot({path:out+'/'+key+'.png'});
      assert.equal(data.theme,colorScheme);
      assert.equal(data.overflow+data.clipped+data.images,0,key);
      return data;
    }
    for (const [route,name] of [['/docs/project/how-we-work/','fixture'],['/docs/project/','project'],['/docs/components/','catalog'],
        ['/docs/project/next-actions/','next-actions'],['/docs/decisions/','decisions'],['/docs/architecture/overview/','overview'],
        ['/docs/project/tzdm-ao-1u/','variant-1u'],['/docs/project/tzdm-ao-3u/','variant-3u']]) {
      const before = baseline && await capture(baseline,route,'before-'+name);
      const after = await capture(origin,route,'after-'+name);
      if (before) for (const field of ['font','line','spacing']) assert.equal(after[field],before[field]);
      if (name==='catalog') {
        const text = await page.locator('article').innerText();
        assert.doesNotMatch(text,/No component record is published/);
        assert.match(text,new RegExp('Records\\s+'+records+'\\b'));
      }
    }
    for (const [route,name,expect] of [['/docs/components/catalog/','catalog-list',/OPA4197IPWR/],
        ['/docs/components/records/','records',/TMUX7412FRRPR/],
        ['/docs/components/records/tmux7412frrpr/','record',/TMUX7412FRRPR/],
        ['/docs/components/integration/','integration',/No cross-component integration rule is declared/]]) {
      await capture(origin,route,name);
      assert.match(await page.locator('article').innerText(),expect,name);
    }
    for (const id of ['tzdm-ao-1u','tzdm-ao-3u']) {
      const route = '/docs/project/'+id+'/bom/';
      await capture(origin,route,'bom-'+id.slice(-2));
      const article = page.locator('article');
      const text = await article.innerText();
      assert.match(text,/OPA4197IPWR/);
      assert.match(text,/C2057327/);
      assert.match(text,/not verified/);
      assert.match(text,/BAT54S,215/);
      assert.match(text,/Unverified · physical hold/);
      assert.equal(await page.locator('#opa4197ipwr').count(),1);
      const href = await article.locator('table a[href="/docs/components/records/opa4197ipwr/"]').first().getAttribute('href');
      assert.equal((await fetch(origin+href)).status,200,href);
      const fitted = article.locator('table').nth(1);
      assert(await fitted.evaluate(t=>t.parentElement.scrollWidth>=t.parentElement.clientWidth && getComputedStyle(t.parentElement).overflowX==='auto'));
      await fitted.scrollIntoViewIfNeeded();
      await page.screenshot({path:out+'/after-bom-'+id.slice(-2)+'-table-'+width+'-'+colorScheme+'.png'});
      await page.goto(origin+'/docs/project/'+id+'/',{waitUntil:'networkidle'});
      assert.equal(await page.locator('article a[href="'+route+'"]').count()>0,true,'variant links its BOM');
    }
    for (const variant of viewers) {
      const docs = variant.docs;
      modelRequests.length = 0;
      await page.goto(origin+docs,{waitUntil:'networkidle'});
      const iframe = page.locator(`article iframe[src="/${variant.route}"]`);
      assert.equal(await iframe.count(),1,variant.id+' embeds its viewer');
      assert.equal(await page.locator(`article a[href="/${variant.route}"]`).count()>0,true,variant.id+' links the larger viewer');
      await iframe.scrollIntoViewIfNeeded();
      const frame = page.frameLocator(`article iframe[src="/${variant.route}"]`);
      assert.equal((await viewerState(frame,['idle'])).state,'idle');
      await page.waitForTimeout(300);
      assert.deepEqual(modelRequests,[],variant.id+' fetched a model before it was requested');
      await frame.locator('#start').click();
      await exerciseViewer(frame,variant.id+'-embed-'+width+'-'+colorScheme);
      assert(modelRequests.some(isModel));
      assert(await iframe.evaluate((f)=>f.getBoundingClientRect().height>=f.contentDocument.documentElement.scrollHeight-2),'embed height follows its content');
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,variant.id+' embed overflow');
      await page.screenshot({path:`${out}/after-viewer-embed-${variant.id.slice(-2)}-${width}-${colorScheme}.png`});
      await capture(origin,'/'+variant.route,'viewer-'+variant.id.slice(-2));
      await exerciseViewer(page,variant.id+'-standalone-'+width+'-'+colorScheme);
      for (const model of variant.models.slice(1)) {
        const shot = await snap(page,()=>page.locator('#model').selectOption(model.id));
        await page.waitForFunction((id)=>document.getElementById('stage').dataset.model===id && document.getElementById('stage').dataset.state==='ready',model.id);
        const ready = await snap(page,()=>page.locator('button[data-view=front]').click());
        assert(ready.drawn > 0.02 && ready.hash !== shot.hash, variant.id+' model '+model.id+' did not render');
      }
      assert.match(await page.locator('.info').textContent(),new RegExp(variant.models[0].files[0].sha256));
      assert.match(await page.locator('.info').innerText(),/Unverified · physical hold|installed/i);
    }
    await capture(origin,'/','home');
    await capture(origin,'/docs/verification/','grid');
    for (const id of ['tzdm-ao-1u','tzdm-ao-3u']) {
      await page.goto(origin+'/docs/project',{waitUntil:'networkidle'});
      assert.equal(page.url(),origin+'/docs/project/');
      const link = page.locator('article a').getByText(id,{exact:true}).or(page.locator('article a').filter({hasText:id})).first();
      await link.focus();
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab');
      assert(await link.evaluate(a=>a.matches(':focus-visible')));
      await page.keyboard.press('Enter');
      const route = '/docs/project/'+id+'/';
      await page.waitForURL(origin+route);
      await page.reload();
      await page.getByText('Unverified · physical hold',{exact:true}).first().waitFor();
      await capture(origin,route,id);
      await page.locator('nav[aria-label=Breadcrumb] a[href="/docs/project/"]').first().click();
      await page.waitForURL(origin+'/docs/project/');
    }
    await page.close();
  }
  // Fallbacks and refusals, once: WebGL off, a tampered model and a missing model.
  const scenarios = [
    ['webgl-off', 'fallback', 'webgl', (context) => context.addInitScript(() => {
      const original = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (type, ...rest) { return /webgl/.test(type) ? null : original.call(this, type, ...rest); };
    })],
    ['tampered', 'error', 'stale', (context) => context.route(/\/viewer\/.*\.glb$/, async (route) => {
      const response = await route.fetch();
      const body = Buffer.from(await response.body()); body[body.length >> 1] ^= 0xff;
      await route.fulfill({response, body});
    })],
    ['missing', 'error', 'missing', (context) => context.route(/\/viewer\/.*\.glb$/, (route) => route.fulfill({status:404, body:'missing'}))],
  ];
  for (const [name, state, code, setup] of scenarios) for (const variant of viewers) {
    const context = await browser.newContext({viewport:{width:1440,height:900},colorScheme:'light',locale:'en'});
    await setup(context);
    const page = await context.newPage();
    const models = [];
    page.on('request', (request) => { if (isModel(request.url())) models.push(request.url()); });
    await page.goto(origin+'/'+variant.route);
    const result = await viewerState(page,['ready','error','fallback']);
    assert.equal(result.state,state,name+' '+JSON.stringify(result));
    assert.equal(result.error,code,name);
    assert.equal(await page.locator('#stage canvas').count(),0,name+' left a canvas');
    assert(await page.locator('#fallback').isVisible(),name+' fallback renders hidden');
    for (const img of await page.locator('#fallback img').all()) {
      await img.scrollIntoViewIfNeeded();
      assert(await img.evaluate((i)=>i.complete && i.naturalWidth>0),name+' fallback render did not load');
    }
    const message = await page.locator('#error').innerText();
    if (code === 'stale') assert.match(message,new RegExp('rejected.*SHA-256.*('+variant.models[0].files.map((f)=>f.sha256).join('|')+')'),name);
    if (code === 'missing') assert.match(message,/HTTP 404/,name);
    if (code === 'webgl') { assert.match(message,/WebGL/); assert.deepEqual(models,[],'no model download without WebGL'); }
    await page.screenshot({path:`${out}/after-viewer-${name}-${variant.id.slice(-2)}.png`,fullPage:true});
    await context.close();
  }
} finally {await browser.close()}
