// Run with: node --test tests/dashboard_recovery.test.cjs
// Execute the actual dashboard script with a simulated DOM and mocked API.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

test('recover from a 503, malformed data and render failures without replacing the dashboard', async () => {
  const source = fs.readFileSync(path.join(__dirname, '../static/index.html'), 'utf8');
  const [html, script] = source.split('<script>');
  const code = script.split('</script>')[0];
  const nodes = new Map([...html.matchAll(/<([a-z][a-z0-9-]*)\b[^>]*\bid=["']([^"']+)["'][^>]*>/gi)].map(m => [
    m[2], {value:'', textContent:'', innerHTML:'', style:{}, dataset:{},
      classList:{toggle(){}, add(){}, remove(){}}, setAttribute(){}, focus(){}, querySelectorAll(){return [];}}
  ]));
  const document = {getElementById:id=>nodes.get(id)||null,
    querySelector:q=>q==='main'?nodes.get('workspace-main'):null, querySelectorAll:()=>[], addEventListener(){}};
  const snapshot = {today:'2026-12-02', inventory:[], requests:[], draft_pos:[], open_pos:[], quotes:[], live_txns:[]};
  let mode='ok', calls=0;
  const fetch = async () => {
    calls++;
    if (mode==='network') throw new Error('network error');
    return {ok:mode!=='503', status:mode==='503'?503:200,
      json:async()=>mode==='shape'?{inventory:[]}:snapshot};
  };
  const app = new Function('document','fetch','window','setTimeout','console',
    code.replace(/loadState\(\);\s*$/, 'return {loadState, refreshAfterMutation, getState(){return STATE}};')
  )(document,fetch,{addEventListener(){}},()=>{}, {error(){}});
  const original=nodes.get('kpi-grid');
  assert.equal(await app.loadState(),true);
  mode='503';
  assert.equal(await app.loadState(),false);
  assert.equal(nodes.get('workspace-main').dataset.loadState,'connection-error');
  assert.equal(nodes.get('kpi-grid'),original);
  assert.equal(app.getState(),null);
  mode='ok';
  assert.equal(await app.loadState(),true);
  mode='shape';
  assert.equal(await app.loadState(),false);
  assert.equal(nodes.get('workspace-main').dataset.loadState,'data-error');
  mode='network';
  assert.equal(await app.loadState(),false);
  mode='ok';
  nodes.delete('kpi-grid');
  assert.equal(await app.loadState(),false);
  assert.equal(nodes.get('workspace-main').dataset.loadState,'render-error');
  nodes.set('kpi-grid',original);
  assert.equal(await app.loadState(),true);
  const before=calls;
  await Promise.all([app.loadState(),app.loadState()]);
  assert.equal(calls,before+1);
  assert.equal(await app.refreshAfterMutation({state:snapshot}),true);
});
