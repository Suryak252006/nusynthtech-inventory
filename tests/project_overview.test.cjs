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
    code.replace(/loadState\(\);\s*$/, 'return {renderProjectOverview, selectProject, backToProjects, renderVendorDirectory, selectVendor, backToVendorList, setState(value){STATE=value}};')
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

test('vendor directory merges matching codes and names, then shows recorded detail context', () => {
  const {app, nodes} = createDashboard();
  app.setState({
    inventory: [
      {'Item Code':'RAW-01', 'Item Name':'Acetone', 'Vendor Name':'North Chemicals', Preferred_Vendor:'NC-01', Unit:'L', Usable_SOH:12, Reorder_Level:5, Last_Price:30},
      {'Item Code':'RAW-02', 'Item Name':'Ethanol', 'Vendor Name':'Another Supplier', Preferred_Vendor:'AS-02', Unit:'L', Usable_SOH:8, Reorder_Level:4, Last_Price:22}
    ],
    quotes: [
      {'Item Code':'RAW-01', 'Item Name':'Acetone', Vendor:'North Chemicals', Quote:'Q-101', Rate_Ex_GST:32, 'Stock Unit':'L', Landed_Ex_GST_StdOrder:35, MOQ_Pack:'5 L', Lead_Time_Days:3, Payment:'Net 30'},
      {'Item Code':'RAW-03', 'Item Name':'Methanol', Vendor:'Quote-only <Vendor>', Quote:'Q-102', Rate_Ex_GST:40, 'Stock Unit':'L'}
    ],
    draft_pos: [
      {po_id:'PO-101', vendor_code:'NC-01', vendor_name:'North Chemicals', status:'DRAFT', item_code:'RAW-01', item_name:'Acetone', qty:5, unit:'L', pending_qty:5, expected_date:'2026-07-01', total_ex_gst:160}
    ],
    open_pos: [
      {po_id:'PO-102', vendor_code:'NC-01', vendor_name:'North Chemicals', status:'OPEN', item_code:'RAW-01', item_name:'Acetone', qty:10, unit:'L', pending_qty:4, expected_date:'2026-07-05', total_ex_gst:320}
    ]
  });

  app.renderVendorDirectory();
  const list = nodes.get('vendor-list-table').innerHTML;
  assert.match(list, /North Chemicals/);
  assert.match(list, /Quote-only &lt;Vendor&gt;/);
  assert.equal((list.match(/North Chemicals/g) || []).length, 1);
  assert.match(list, /<td>1<\/td>\s*<td>1<\/td>\s*<td>2<\/td>/);

  app.selectVendor('code:nc-01');
  assert.equal(nodes.get('vendor-list-view').classList.contains('hidden'), true);
  assert.equal(nodes.get('vendor-detail-view').classList.contains('hidden'), false);
  assert.equal(nodes.get('inventory-vendors-view').classList.contains('hidden'), false);
  assert.equal(nodes.get('inventory-stock-view').classList.contains('hidden'), true);
  const detail = nodes.get('vendor-detail').innerHTML;
  assert.match(detail, /RAW-01/);
  assert.match(detail, /Q-101/);
  assert.match(detail, /PO-101/);
  assert.match(detail, /PO-102/);
  assert.doesNotMatch(detail, /Quote-only|Another Supplier/);

  app.backToVendorList();
  assert.equal(nodes.get('vendor-list-view').classList.contains('hidden'), false);
  assert.equal(nodes.get('vendor-detail-view').classList.contains('hidden'), true);
});

test('vendor records with different codes are not merged by a shared display name', () => {
  const {app, nodes} = createDashboard();
  app.setState({
    inventory: [
      {'Item Code':'RAW-01', 'Item Name':'Acetone', 'Vendor Name':'Shared Name', Preferred_Vendor:'V-01'},
      {'Item Code':'RAW-02', 'Item Name':'Ethanol', 'Vendor Name':'Shared Name', Preferred_Vendor:'V-02'}
    ],
    quotes:[],
    draft_pos:[],
    open_pos:[]
  });

  app.renderVendorDirectory();
  const list = nodes.get('vendor-list-table').innerHTML;
  assert.equal((list.match(/Shared Name/g) || []).length, 2);
  assert.match(list, /V-01/);
  assert.match(list, /V-02/);
});

test('vendor directory shows a truthful empty state when no vendor records exist', () => {
  const {app, nodes} = createDashboard();
  app.setState({inventory:[], quotes:[], draft_pos:[], open_pos:[]});

  app.renderVendorDirectory();

  assert.match(nodes.get('vendor-list-table').innerHTML, /No vendor records are available/);
});
