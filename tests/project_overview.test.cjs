// Run with: node --test tests/project_overview.test.cjs
// Render the actual project overview functions with database-shaped fixtures.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function createDashboard() {
  const source = fs.readFileSync(path.join(__dirname, '../static/index.html'), 'utf8');
  const [html, script] = source.split('<script>');
  const code = script.split('</script>')[0];
  const nodes = new Map([...html.matchAll(/<([a-z][a-z0-9-]*)\b[^>]*\bid=["']([^"']+)["'][^>]*>/gi)].map(match => {
    const classValue = match[0].match(/\bclass=["']([^"']*)["']/i)?.[1] || '';
    const classes = new Set(classValue.split(/\s+/).filter(Boolean));
    return [match[2], {value:'', textContent:'', innerHTML:'', dataset:{},
      classList:{
        toggle(name, force){ if (force === undefined ? !classes.has(name) : force) classes.add(name); else classes.delete(name); },
        add(name){classes.add(name);},
        remove(name){classes.delete(name);},
        contains(name){return classes.has(name);}
      }, setAttribute(){}, focus(){}, querySelectorAll(){return [];}
    }];
  }));
  const document = {
    getElementById:id=>nodes.get(id)||null,
    querySelectorAll:()=>[],
    addEventListener(){}
  };
  const app = new Function('document','fetch','window','setTimeout','console',
    code.replace(/loadState\(\);\s*$/, 'return {renderProjectOverview, selectProject, backToProjects, setState(value){STATE=value}};')
  )(document, async()=>{}, {addEventListener(){}}, ()=>{}, {error(){}});
  return {app, nodes};
}

test('selecting a project shows its requesters, requests and item-based supplier context', () => {
  const {app, nodes} = createDashboard();
  app.setState({
    projects: ['PROJECT-ALPHA', 'PROJECT-BETA'],
    requests: [
      {project:'PROJECT-ALPHA', requester:'Alice <lab>', msg_id:'REQ-1', item_code:'SOL-001', item_name:'Acetone', qty_stock_unit:2, stock_unit:'L', status:'ACTIVE', can_fulfill_now:'NO (SHORTAGE)', time:'2026-12-01', human_check:'Verify quantity'},
      {project:'PROJECT-ALPHA', requester:'Bob', msg_id:'REQ-2', item_code:'SOL-002', item_name:'Ethanol', qty_stock_unit:1, stock_unit:'L', status:'ACTIVE', can_fulfill_now:'YES', time:'2026-12-02', human_check:''},
      {project:'PROJECT-BETA', requester:'Carol', msg_id:'REQ-3', item_code:'SOL-003', item_name:'Methanol', qty_stock_unit:1, stock_unit:'L', status:'ACTIVE', can_fulfill_now:'YES', time:'2026-12-02', human_check:''}
    ],
    inventory: [
      {'Item Code':'SOL-001', 'Item Name':'Acetone', 'Vendor Name':'Catalog Vendor', Preferred_Vendor:'V-01', Unit:'L'},
      {'Item Code':'SOL-002', 'Item Name':'Ethanol', 'Vendor Name':'', Preferred_Vendor:'V-02', Unit:'L'}
    ],
    quotes: [
      {'Item Code':'SOL-001', Vendor:'Quote Vendor', Quote:'Q-1', Rate_Ex_GST:42, 'Stock Unit':'L'}
    ],
    draft_pos: [
      {item_code:'SOL-001', po_id:'PO-1', vendor_name:'PO Vendor', status:'DRAFT'}
    ],
    open_pos:[]
  });

  app.renderProjectOverview();
  assert.match(nodes.get('project-readiness-table').innerHTML, /PROJECT-ALPHA/);
  assert.match(nodes.get('project-readiness-table').innerHTML, /PROJECT-BETA/);
  assert.equal(nodes.get('project-detail-view').classList.contains('hidden'), true);

  app.selectProject('PROJECT-ALPHA');
  assert.equal(nodes.get('project-list-view').classList.contains('hidden'), true);
  assert.equal(nodes.get('project-detail-view').classList.contains('hidden'), false);
  const detail = nodes.get('project-detail').innerHTML;
  assert.match(detail, /Alice &lt;lab&gt;/);
  assert.match(detail, /Bob/);
  assert.match(detail, /REQ-1/);
  assert.match(detail, /Catalog Vendor/);
  assert.match(detail, /Quote Vendor/);
  assert.match(detail, /PO Vendor/);
  assert.match(detail, /does not link vendors or POs directly to projects/);
  assert.doesNotMatch(detail, /Carol|PROJECT-BETA/);

  app.backToProjects();
  assert.equal(nodes.get('project-list-view').classList.contains('hidden'), false);
  assert.equal(nodes.get('project-detail-view').classList.contains('hidden'), true);
});
