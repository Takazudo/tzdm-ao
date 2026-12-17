import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';

const records = JSON.parse(readFileSync('circuit/publication/selection.json','utf8')).expect.records;
assert(records > 0);

const origin = process.argv[2] || 'http://127.0.0.1:8881';
const baseline = process.argv[3];
const out = 'visual-results';
mkdirSync(out, {recursive:true});
const browser = await chromium.launch({executablePath:process.env.CHROMIUM});
const report = [];
try {
  for (const path of ['/docs/claude/', '/files/private', '/missing', '/assets/component-previews/models/no.glb']) {
    assert.equal((await fetch(origin+path)).status,404,path);
  }
  for (const width of [390,1440]) for (const colorScheme of ['light','dark']) {
    const page = await browser.newPage({viewport:{width,height:width===390?844:900},colorScheme,locale:'en'});
    page.setDefaultTimeout(5000);
    async function capture(host,path,label) {
      const response = await page.goto(host+path,{waitUntil:'networkidle'});
      assert.equal(response.status(),200);
      assert.equal(new URL(page.url()).pathname,path);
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
} finally {await browser.close()}
