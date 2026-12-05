/**
 * Masterlog connection (version 11: guards your data with authenticator codes; updates itself).
 *
 * Version 11 (Masterlog 2.1): your library now lives on your devices and syncs through this script into your Drive,
 * sealed so that only your devices can read it. Adding a device needs the 6-digit code from your authenticator app
 * (or one of your recovery codes); every device gets its own key, which you can disconnect from Masterlog's
 * Settings → Sync. Keys are stored only as hashes and checked in constant time; wrong codes and keys are limited.
 * It also works on its own, without a sheet: script.google.com → New project, paste, deploy (that's how a friend
 * gets their own, separate Masterlog sync in their own Google account).
 * When Masterlog gets a newer connection script, the app
 * sends it here and this script replaces its own code and moves its web app link to the new version, so you
 * never paste it again. Only your connected Masterlog can do that (it must carry the secret key), and the code
 * comes from the app you already trust to update itself. Needs, once: the Apps Script API switched on
 * (script.google.com → Settings) and the manifest from Masterlog's Settings (Project Settings → appsscript.json). Besides reading and writing the sheet, it lets more PCs use Masterlog:
 * a new PC asks here, you tick Allow next to its code in the "Masterlog PCs" tab, and it gets its own key.
 * It also keeps your PCs in step (All Time Classic, hidden games, DLC marks, covers, your ambience track)
 * and passes your account keys between them sealed, so this script never sees them in the clear.
 * Deploying asks for Google Drive access: your own covers and ambience track are kept in a private
 * "Masterlog (app files)" folder in your Drive.
 *
 * Paste this into your sheet (Extensions → Apps Script), then Deploy → New deployment →
 * Web app, Execute as: Me, Who has access: Anyone. Copy the Web app link into the app's Settings.
 *
 * The sheet itself stays private. The app pairs with this script once and gets a secret key;
 * every later request must carry that key. To disconnect the app, run resetConnection() below.
 */

const TABS = { games: 'Games', plays: 'Playthroughs', books: 'Books' };
const FIRST_HEADERS = ['Game', 'Book'];

/* keys and codes only ever come in a request's body, never in a link (links end up in logs and histories) */
function doGet(e) {
  const p = (e && e.parameter) || {};
  if (p.action === 'read' && p.key && SCRIPT_GET_READ_) return respond_(p);   // only for Masterlog before 2.1
  return respond_({ action: 'hello' });
}

function doPost(e) {
  let body = {};
  if (e && e.postData && String(e.postData.contents || '').length > 45 * 1024 * 1024) return respond_({ action: 'too_big' });
  try { body = JSON.parse((e && e.postData && e.postData.contents) || '{}'); } catch (err) { body = {}; }
  return respond_(body && typeof body === 'object' ? body : {});
}
const SCRIPT_GET_READ_ = true;

/** Run this from the editor to disconnect every device at once. With authenticator codes on, every device
    (the first one back too) needs a code to connect again. */
function resetConnection() {
  const props = PropertiesService.getScriptProperties();
  ['KEY', 'KEY_HASH', 'DEVICES', 'PENDING'].forEach(k => props.deleteProperty(k));
  Object.keys(props.getProperties()).forEach(k => { if (k.indexOf('WRAP_') === 0) props.deleteProperty(k); });
}

function respond_(p) {
  let out;
  try {
    out = route_(p);
  } catch (err) {
    out = { error: String((err && err.message) || err) };
  }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function route_(p) {
  const props = PropertiesService.getScriptProperties();
  migrateKeys_(props);
  const hasMain = !!props.getProperty('KEY_HASH');
  if (p.action === 'hello') return { masterlog: true, script: 11, totp: !!props.getProperty('TOTP'), sheet: !!ss_() };
  if (p.action === 'too_big') return { error: 'That\'s too much to send at once.' };
  if (p.action === 'pair') {
    if (hasMain) return withLock_(() => pairDevice_(p));   // another device: needs your authenticator code (or you allow it in the sheet)
    if (props.getProperty('TOTP')) {          // after resetConnection, the first device back needs a code too
      const checked = withLock_(() => joinCode_(props, p));
      if (checked.error || checked.need_code) return checked;
    }
    const fresh = newKey_();
    props.setProperty('KEY_HASH', hash_(fresh));
    try { devicesSheet_(); } catch (err) {}
    return { key: fresh, device: 'main', title: title_() };
  }
  if (p.action === 'device_poll') return withLock_(() => pollDevice_(p));
  const device = whoIs_(p.key, p.action === 'read');
  if (!device) {
    return { error: 'This device isn\'t connected (or was disconnected). Connect it again in Masterlog\'s Settings.', code: 'auth' };
  }
  p.device = device;
  if (p.action === 'devices') return devicesList_(p);
  if (p.action === 'device_revoke') return withLock_(() => revokeDevice_(p));
  if (p.action === 'totp_setup') return withLock_(() => totpSetup_(p));
  if (p.action === 'totp_confirm') return withLock_(() => totpConfirm_(p));
  if (p.action === 'lockdown') return withLock_(() => lockdown_(p));
  if (p.action === 'sheet_write') return withLock_(() => sheetWrite_(p));
  if (p.action === 'device_wrap') return withLock_(() => wrapFor_(p));
  if (p.action === 'file_put') return withLock_(() => filePut_(p));
  if (p.action === 'file_get') return fileGet_(p);
  if (p.action === 'read') return read_();
  if (p.action === 'update') return withLock_(() => update_(p));
  if (p.action === 'add') return withLock_(() => add_(p));
  if (p.action === 'delete') return withLock_(() => delete_(p));
  if (p.action === 'self_update') {        // rewriting this script: only your first device (or with a code)
    if (device !== 'main' && !(props.getProperty('TOTP') && codeOk_(props, p.code))) return { error: 'Only your first device can update this script.', code: 'not_main' };
    return withLock_(() => selfUpdate_(p));
  }
  if (p.action === 'restore') return withLock_(() => restore_(p));
  if (p.action === 'rank') return withLock_(() => rank_(p));
  if (p.action === 'state_get') return stateGet_(p.device);
  if (p.action === 'state_put') return withLock_(() => statePut_(p));
  return { error: 'Unknown action: ' + p.action };
}

function withLock_(fn) {
  const lock = LockService.getScriptLock();
  lock.waitLock(15000);
  try {
    const result = fn();
    SpreadsheetApp.flush();
    return result;
  } finally {
    lock.releaseLock();
  }
}

/* ---------- reading ---------- */

function sheetFor_(tab) {
  if (!ss_()) throw new Error('This connection has no sheet (it only syncs). Export as a file instead.');
  const name = TABS[tab];
  if (!name) throw new Error('Unknown tab: ' + tab);
  const sh = ss_().getSheetByName(name);
  if (!sh) throw new Error('The sheet has no "' + name + '" tab.');
  return sh;
}

function headerRow_(sh) {
  const top = sh.getRange(1, 1, Math.min(10, sh.getMaxRows()), 1).getDisplayValues();
  for (let i = 0; i < top.length; i++) {
    if (FIRST_HEADERS.indexOf(String(top[i][0]).trim()) >= 0) return i + 1;
  }
  throw new Error('Couldn\'t find the header row in ' + sh.getName());
}

function options_(sh, headerRow, cols) {
  const rules = sh.getRange(headerRow + 1, 1, 1, cols).getDataValidations()[0];
  const headers = sh.getRange(headerRow, 1, 1, cols).getDisplayValues()[0];
  const out = {};
  rules.forEach((rule, i) => {
    if (!rule) return;
    const type = rule.getCriteriaType();
    const vals = rule.getCriteriaValues();
    const T = SpreadsheetApp.DataValidationCriteria;
    if (type === T.VALUE_IN_LIST) out[headers[i]] = vals[0].filter(String);
    else if (type === T.VALUE_IN_RANGE) out[headers[i]] = vals[0].getDisplayValues().map(r => r[0]).filter(String);
    else if (type === T.CHECKBOX) out[headers[i]] = 'checkbox';
  });
  return out;
}

function table_(tab) {
  const sh = ss_() && ss_().getSheetByName(TABS[tab]);
  if (!sh) return null;
  const h = headerRow_(sh);
  const cols = sh.getLastColumn();
  const last = sh.getLastRow();
  const values = last > h ? sh.getRange(h + 1, 1, last - h, cols).getDisplayValues() : [];
  const headers = sh.getRange(h, 1, 1, cols).getDisplayValues()[0];
  const rows = [];
  values.forEach((r, i) => { if (String(r[0]).trim()) rows.push({ row: h + 1 + i, values: r }); });
  return { headers: headers, rows: rows, options: options_(sh, h, cols) };
}

/* script 8: a 'Release date' column at the end of the Games tab. Masterlog only writes a date there when you set
   one (in Modify); it tells same-named games apart (an original and its remake) and sorts your games by age. */
function ensureReleaseColumn_() {
  const sh = sheetFor_('games');
  const h = headerRow_(sh);
  const cols = sh.getLastColumn();
  const headers = sh.getRange(h, 1, 1, cols).getDisplayValues()[0];
  if (headers.some(x => /^release date$/i.test(String(x).trim()))) return;
  sh.insertColumnAfter(cols);
  const cell = sh.getRange(h, cols + 1);
  sh.getRange(h, cols).copyTo(cell, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
  cell.setValue('Release date');
  const below = sh.getRange(h + 1, cols + 1, Math.max(1, sh.getMaxRows() - h), 1);
  below.clearDataValidations();   // a new column takes over its neighbour's dropdown or checkbox
  below.setNumberFormat('yyyy-mm-dd');
}

/* script 10: columns added after the sheet was made took over the rules of the column next to them, so Release
   date ended up with Type's "Live service, Modded" list (saving a date failed) or a checkbox (the date was saved
   as FALSE), and Upgrade owned got Type's list too. Put the right rules back. Costs one look per column when
   nothing needs fixing. */
const COLUMN_RULES_ = { games: { 'release date': 'none', 'upgrade owned': 'checkbox' } };

function repairColumns_() {
  const CB = SpreadsheetApp.DataValidationCriteria.CHECKBOX;
  Object.keys(COLUMN_RULES_).forEach(tab => {
    const sh = ss_().getSheetByName(TABS[tab]);
    if (!sh) return;
    const h = headerRow_(sh), n = sh.getMaxRows() - h;
    if (n < 1) return;
    const headers = sh.getRange(h, 1, 1, sh.getLastColumn()).getDisplayValues()[0].map(x => String(x).trim().toLowerCase());
    Object.keys(COLUMN_RULES_[tab]).forEach(name => {
      const c = headers.indexOf(name);
      if (c < 0) return;
      const range = sh.getRange(h + 1, c + 1, n, 1);
      const rules = range.getDataValidations().map(r => r[0]);
      if (COLUMN_RULES_[tab][name] === 'checkbox') {
        if (rules.some(r => !r || r.getCriteriaType() !== CB)) range.setDataValidation(SpreadsheetApp.newDataValidation().requireCheckbox().build());
        return;
      }
      if (!rules.some(r => r)) return;
      range.clearDataValidations();
      // what an unwanted checkbox left behind (TRUE or FALSE) isn't a date: clear it, in as few steps as possible
      const vals = range.getValues(), forms = range.getFormulas();
      let start = -1;
      for (let i = 0; i <= n; i++) {
        const junk = i < n && typeof vals[i][0] === 'boolean' && !forms[i][0];
        if (junk && start < 0) start = i;
        if (!junk && start >= 0) { sh.getRange(h + 1 + start, c + 1, i - start, 1).clearContent(); start = -1; }
      }
    });
  });
  // a replay's Game dropdown listed the Games tab down to a fixed row, so a game added below it couldn't get a
  // replay; once, open it up to the whole column
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty('PLAYS_GAME_RULE') === '10') return;
  const plays = ss_().getSheetByName(TABS.plays), games = ss_().getSheetByName(TABS.games);
  if (!plays || !games) return;
  const ph = headerRow_(plays), gh = headerRow_(games), pn = plays.getMaxRows() - ph;
  if (pn >= 1 && String(plays.getRange(ph, 1).getDisplayValue()).trim() === 'Game') {
    const col = plays.getRange(ph + 1, 1, pn, 1);
    const fromGames = col.getDataValidations().some(r => {
      const rule = r[0];
      if (!rule || rule.getCriteriaType() !== SpreadsheetApp.DataValidationCriteria.VALUE_IN_RANGE) return false;
      const src = rule.getCriteriaValues()[0];
      return src && src.getSheet().getName() === games.getName() && src.getColumn() === 1;
    });
    if (fromGames) col.setDataValidation(SpreadsheetApp.newDataValidation().requireValueInRange(games.getRange('A' + (gh + 1) + ':A'), true).build());
  }
  props.setProperty('PLAYS_GAME_RULE', '10');
}

function read_() {
  if (!ss_()) return { title: '', games: null, plays: null, books: null, ranking: [], script: 11, nosheet: true };
  try { ensureReleaseColumn_(); } catch (e) {}
  try { repairColumns_(); } catch (e) {}
  return {
    title: title_(),
    games: table_('games'),
    plays: table_('plays'),
    books: table_('books'),
    ranking: ranking_(),
    script: 11,
  };
}

/* ---------- your ranking (Ranking tab: Rank | Game | Note) ---------- */
function rankingSheet_(create) {
  const ss = ss_();
  if (!ss) return null;
  let sh = ss.getSheetByName('Ranking');
  if (!sh && create) { sh = ss.insertSheet('Ranking'); sh.getRange(1, 1, 1, 3).setValues([['Rank', 'Game', 'Note']]).setFontWeight('bold'); sh.setFrozenRows(1); }
  return sh;
}

function ranking_() {
  const sh = rankingSheet_(false);
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, 3).getDisplayValues()
    .filter(r => String(r[1]).trim())
    .map(r => ({ rank: Number(r[0]) || 0, game: String(r[1]).trim(), note: String(r[2] || '') }))
    .sort((a, b) => (a.rank || 9999) - (b.rank || 9999));
}

function rank_(p) {
  const list = (p.list || []).map(x => typeof x === 'string' ? { game: x, note: '' } : x).filter(x => x && String(x.game).trim());
  const sh = rankingSheet_(true);
  if (!sh) return { error: 'This connection has no sheet.' };
  const last = sh.getLastRow();
  if (last > 1) sh.getRange(2, 1, last - 1, 3).clearContent();
  if (list.length) sh.getRange(2, 1, list.length, 3).setValues(list.map((x, i) => [i + 1, String(x.game).trim(), x.note || (i < 10 ? 'All-time favourite' : '')]));
  return { ok: true, count: list.length };
}

/* ---------- writing ---------- */

function columnOf_(sh, headerRow, header) {
  const headers = sh.getRange(headerRow, 1, 1, sh.getLastColumn()).getDisplayValues()[0];
  const i = headers.indexOf(header);
  if (i < 0) throw new Error('No column called "' + header + '" in ' + sh.getName());
  return i + 1;
}

function locate_(sh, headerRow, row, name) {
  if (row && name) {
    const at = String(sh.getRange(row, 1).getDisplayValue()).trim();
    if (at === String(name).trim()) return row;
  }
  if (!name) return row;
  const col = sh.getRange(headerRow + 1, 1, Math.max(1, sh.getLastRow() - headerRow), 1).getDisplayValues();
  for (let i = 0; i < col.length; i++) {
    if (String(col[i][0]).trim() === String(name).trim()) return headerRow + 1 + i;
  }
  throw new Error('Couldn\'t find "' + name + '" in ' + sh.getName() + '. Sync and try again.');
}

function write_(sh, row, headerRow, changes, force, grow) {
  const skipped = [];
  const mayReplace = (force || []).map(String), mayGrow = (grow || []).map(String);
  const T = SpreadsheetApp.DataValidationCriteria;
  Object.keys(changes || {}).forEach(header => {
    const cell = sh.getRange(row, columnOf_(sh, headerRow, header));
    // filled in by the sheet, unless you set it yourself (a run you finished long ago gets the date you pick)
    if (cell.getFormula() && mayReplace.indexOf(header) < 0) { skipped.push(header); return; }
    let v = changes[header];
    const rule = cell.getDataValidation();
    if (rule && rule.getCriteriaType() === T.CHECKBOX) {
      // never turn a date or a name into FALSE without saying so
      if (v !== '' && v !== null && v !== undefined && typeof v !== 'boolean' && !/^(true|false)$/i.test(String(v))) throw new Error(header + ' has a checkbox in row ' + row + ', so it can\'t hold "' + v + '". Sync and try again.');
      v = v === true || /^true$/i.test(String(v));
    }
    else if (typeof v === 'string' && /^-?\d+(\.\d+)?$/.test(v.trim())) v = Number(v);
    if (v === null || v === undefined) v = '';
    // script 10: a platform Masterlog knows but your Lists tab doesn't yet goes into the list first
    if (rule && v !== '' && mayGrow.indexOf(header) >= 0 && rule.getCriteriaType() === T.VALUE_IN_RANGE) growList_(rule.getCriteriaValues()[0], String(v));
    try { cell.setValue(v); }
    catch (err) { throw new Error(header + ': ' + String((err && err.message) || err)); }
  });
  return skipped;
}

function growList_(range, value) {
  if (!range) return;
  const vals = range.getDisplayValues();
  if (vals.some(r => String(r[0]).trim() === value)) return;
  const free = vals.findIndex(r => !String(r[0]).trim());
  if (free < 0) throw new Error('The list "' + value + '" belongs in is full (' + range.getSheet().getName() + '!' + range.getA1Notation() + ').');
  range.getCell(free + 1, 1).setValue(value);
}

function update_(p) {
  const sh = sheetFor_(p.tab);
  const h = headerRow_(sh);
  const row = locate_(sh, h, Number(p.row), p.name);
  const skipped = write_(sh, row, h, p.changes, p.force, p.grow);
  return { ok: true, row: row, skipped: skipped };
}

function add_(p) {
  const sh = sheetFor_(p.tab);
  const h = headerRow_(sh);
  const first = String((p.values || {})[sh.getRange(h, 1).getDisplayValue()] || '').trim();
  if (!first) throw new Error('A name is required.');
  const col = sh.getRange(h + 1, 1, Math.max(1, sh.getMaxRows() - h), 1).getDisplayValues();
  let row = 0;
  for (let i = 0; i < col.length; i++) {
    const v = String(col[i][0]).trim();
    if (v.toLowerCase() === first.toLowerCase() && p.tab !== 'plays') throw new Error('"' + first + '" is already in ' + sh.getName() + '.');
    if (!v && !row) row = h + 1 + i;
  }
  if (!row) { sh.insertRowAfter(sh.getMaxRows()); row = sh.getMaxRows(); }
  const skipped = write_(sh, row, h, p.values, p.force, p.grow);
  // a game you finished long ago (added from your Top 100, say): don't let the sheet stamp today as its finish date
  if (p.finished_unknown) {
    const headers = sh.getRange(h, 1, 1, sh.getLastColumn()).getDisplayValues()[0];
    const c = headers.findIndex(x => /completed/i.test(x));
    if (c >= 0) sh.getRange(row, c + 1).setValue('unknown date');
  }
  return { ok: true, row: row, skipped: skipped };
}

/* deleting a row hands back everything in it, so the app can put it back (Undo) */
function delete_(p) {
  const sh = sheetFor_(p.tab);
  const h = headerRow_(sh);
  const row = locate_(sh, h, Number(p.row), p.name);
  if (row <= h) throw new Error('That row can\'t be deleted.');
  const width = sh.getLastColumn();
  const range = sh.getRange(row, 1, 1, width);
  const saved = { tab: p.tab, row: row, values: range.getValues()[0], formulas: range.getFormulas()[0] };
  saved.values = saved.values.map(v => v instanceof Date ? { date: v.toISOString() } : v);
  sh.deleteRow(row);
  return { ok: true, deleted: saved };
}

function restore_(p) {
  const d = p.deleted || {};
  const sh = sheetFor_(d.tab);
  const h = headerRow_(sh);
  const width = (d.values || []).length;
  if (!width) throw new Error('Nothing to put back.');
  const row = Math.max(h + 1, Math.min(Number(d.row) || sh.getLastRow() + 1, sh.getLastRow() + 1));
  if (row <= sh.getLastRow()) sh.insertRowBefore(row); else if (row > sh.getMaxRows()) sh.insertRowAfter(sh.getMaxRows());
  const neighbour = row > h + 1 ? row - 1 : row + 1;
  if (neighbour <= sh.getLastRow() && neighbour !== row) {
    const src = sh.getRange(neighbour, 1, 1, width), dest = sh.getRange(row, 1, 1, width);
    src.copyTo(dest, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
    src.copyTo(dest, SpreadsheetApp.CopyPasteType.PASTE_DATA_VALIDATION, false);
  }
  for (let c = 0; c < width; c++) {
    const cell = sh.getRange(row, c + 1);
    const f = (d.formulas || [])[c];
    let v = d.values[c];
    if (v && typeof v === 'object' && v.date) v = new Date(v.date);
    if (f) cell.setFormula(f); else cell.setValue(v === null || v === undefined ? '' : v);
  }
  return { ok: true, row: row };
}

/* ---------- what your PCs share besides the sheet (kept in this script's private properties) ---------- */
function stateRead_() {
  const props = PropertiesService.getScriptProperties();
  const n = Number(props.getProperty('STATE_N') || 0);
  let text = '';
  for (let i = 0; i < n; i++) text += props.getProperty('STATE_' + i) || '';
  try { return text ? JSON.parse(text) : {}; } catch (err) { return {}; }
}

function statePut_(p) {
  const cur = stateRead_();
  const incoming = p.sections || {};
  Object.keys(incoming).forEach(function (k) {
    const s = incoming[k];
    if (s && (!cur[k] || Number(s.t || 0) > Number(cur[k].t || 0))) cur[k] = { t: Number(s.t || 0), data: s.data };
  });
  const text = JSON.stringify(cur);
  if (text.length > 380000) throw new Error('Too much to keep in step between PCs.');
  const props = PropertiesService.getScriptProperties();
  const old = Number(props.getProperty('STATE_N') || 0);
  const parts = {};
  let n = 0;
  for (let i = 0; i < text.length; i += 2500) parts['STATE_' + (n++)] = text.slice(i, i + 2500);
  parts.STATE_N = String(n);
  props.setProperties(parts);
  for (let i = n; i < old; i++) props.deleteProperty('STATE_' + i);
  return { ok: true };
}

/* ---------- your devices: each has its own key, kept here only as a hash ---------- */
const DEVICES_TAB = 'Masterlog PCs';
const PAIR_TRIES = 5;          // wrong authenticator codes allowed per 15 minutes, for all devices together
const KEY_TRIES = 50;          // wrong keys per 10 minutes before every answer slows down

function ss_() { try { return SpreadsheetApp.getActive(); } catch (err) { return null; } }
function title_() { const ss = ss_(); return ss ? ss.getName() : 'Masterlog'; }
function newKey_() { return Utilities.getUuid().replace(/-/g, '') + Utilities.getUuid().replace(/-/g, ''); }
function devicesRead_() { try { return JSON.parse(PropertiesService.getScriptProperties().getProperty('DEVICES') || '{}'); } catch (err) { return {}; } }
function devicesWrite_(d) { PropertiesService.getScriptProperties().setProperty('DEVICES', JSON.stringify(d)); }
function hex_(bytes) { return bytes.map(b => ('0' + ((b + 256) % 256).toString(16)).slice(-2)).join(''); }
function hash_(text) { return hex_(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(text), Utilities.Charset.UTF_8)); }

/* the same time whether two strings differ in the first letter or the last */
function same_(a, b) {
  a = String(a || ''); b = String(b || '');
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

/* scripts before 11 kept keys as they are; from 11 only their hashes */
function migrateKeys_(props) {
  const raw = props.getProperty('KEY');
  if (raw) { props.setProperty('KEY_HASH', hash_(raw)); props.deleteProperty('KEY'); }
  const devices = devicesRead_();
  let moved = false;
  Object.keys(devices).forEach(id => { if (devices[id].key) { devices[id].hash = hash_(devices[id].key); delete devices[id].key; moved = true; } });
  if (moved) devicesWrite_(devices);
}

function tries_(name, limit, minutes) {
  const cache = CacheService.getScriptCache();
  const n = Number(cache.get(name) || 0);
  return { over: n >= limit, add: () => cache.put(name, String(n + 1), minutes * 60) };
}

function devicesSheet_() {
  const ss = ss_();
  if (!ss) return null;
  let sh = ss.getSheetByName(DEVICES_TAB);
  if (!sh) {
    sh = ss.insertSheet(DEVICES_TAB);
    sh.getRange(3, 1, 1, 5).setValues([['Device', 'Code', 'Asked', 'Allow', 'Status']]).setFontWeight('bold');
    sh.setFrozenRows(3);
    sh.setColumnWidth(1, 220); sh.setColumnWidth(5, 320);
  }
  sh.getRange(1, 1, 1, 2).setValues([['Adding a device', 'Masterlog asks for the code from your authenticator app (Settings → Sync)']]);
  sh.getRange(2, 1).setValue('Without authenticator codes: tick Allow next to the code a new device shows. Untick to disconnect a device.');
  return sh;
}

function deviceRow_(sh, id) {
  if (!sh) return 0;
  const last = sh.getLastRow();
  if (last < 4) return 0;
  const notes = sh.getRange(4, 6, last - 3, 1).getValues();
  for (let i = 0; i < notes.length; i++) if (String(notes[i][0]) === id) return i + 4;
  return 0;
}

/* the code a joining device gives: the newest authenticator code, or one of the recovery codes (used up) */
function joinCode_(props, p) {
  if (!p.code) return { need_code: true, title: title_() };
  const limit = tries_('PAIR_TRIES', PAIR_TRIES, 15);
  if (limit.over) return { error: 'Too many wrong codes. Wait 15 minutes and try again.', code: 'locked' };
  const used = String(p.code).replace(/[\s-]/g, '').toUpperCase();
  if (/^\d{6}$/.test(used) && totpCheck_(props, used)) return { ok: true };
  if (/^[A-Z2-7]{10}$/.test(used)) {
    const codes = JSON.parse(props.getProperty('RECOVERY') || '[]'), h = hash_(used);
    const at = codes.findIndex(x => same_(x, h));
    if (at >= 0) { codes.splice(at, 1); props.setProperty('RECOVERY', JSON.stringify(codes)); return { ok: true, recovery: true }; }
  }
  limit.add();
  return { error: 'That code isn\'t right. Use the newest code in your authenticator app.', code: 'bad_code' };
}

/* a new device: with authenticator codes on, the right code (or a recovery code) lets it in at once */
function pairDevice_(p) {
  const props = PropertiesService.getScriptProperties();
  if (!props.getProperty('TOTP')) return requestDevice_(p);
  const checked = joinCode_(props, p);
  if (checked.error || checked.need_code) return checked;
  const recovery = checked.recovery;
  const id = Utilities.getUuid().replace(/-/g, ''), key = newKey_();
  const devices = devicesRead_();
  if (Object.keys(devices).length >= 30) return { error: 'You have 30 devices connected. Disconnect one in Settings → Sync first.' };
  devices[id] = { hash: hash_(key), name: String(p.name || 'Device').slice(0, 60), pub: String(p.pub || '').slice(0, 100),
                  kind: String(p.kind || 'pc').slice(0, 10), t: Date.now(), last: Date.now() };
  devicesWrite_(devices);
  const left = JSON.parse(props.getProperty('RECOVERY') || '[]').length;
  return { key: key, device: id, title: title_(), recovery_left: recovery ? left : undefined };
}

/* without authenticator codes (scripts set up before 2.1): you tick Allow in the sheet */
function requestDevice_(p) {
  const sh = devicesSheet_();
  if (!sh) return { error: 'Turn on authenticator codes on your first device (Settings → Sync), then add this one with a code.', code: 'need_totp' };
  const props = PropertiesService.getScriptProperties();
  const pending = JSON.parse(props.getProperty('PENDING') || '{}');
  const now = Date.now();
  Object.keys(pending).forEach(k => { if (now - pending[k].t > 3600000) delete pending[k]; });   // a request lasts an hour
  if (Object.keys(pending).length >= 5) return { error: 'Too many devices are waiting to be allowed. Allow or delete them in the Masterlog PCs tab first.' };
  const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let code = '';
  for (let i = 0; i < 6; i++) code += alphabet.charAt(Math.floor(Math.random() * alphabet.length));
  code = code.slice(0, 3) + '-' + code.slice(3);
  const id = Utilities.getUuid().replace(/-/g, '');
  const name = String(p.name || 'New device').slice(0, 60);
  pending[id] = { name: name, code: code, pub: String(p.pub || '').slice(0, 100), kind: String(p.kind || 'pc').slice(0, 10), t: now };
  props.setProperty('PENDING', JSON.stringify(pending));
  const row = Math.max(sh.getLastRow() + 1, 4);
  sh.getRange(row, 1, 1, 6).setValues([[name, code, new Date(), false, 'Waiting: tick Allow if this is your device', id]]);
  sh.getRange(row, 4).insertCheckboxes();
  sh.hideColumns(6);
  return { pending: id, code: code, title: title_(), tab: DEVICES_TAB };
}

function pollDevice_(p) {
  const props = PropertiesService.getScriptProperties();
  const pending = JSON.parse(props.getProperty('PENDING') || '{}');
  const req = pending[p.id];
  if (!req || Date.now() - req.t > 3600000) return { error: 'That request is gone. Start again from Masterlog on the new device.', code: 'gone' };
  const sh = devicesSheet_();
  const row = deviceRow_(sh, p.id);
  if (!row) { delete pending[p.id]; props.setProperty('PENDING', JSON.stringify(pending)); return { error: 'The request was removed from the sheet.', code: 'denied' }; }
  if (sh.getRange(row, 4).getValue() !== true) return { waiting: true, code: req.code };
  const devices = devicesRead_();
  const key = newKey_();
  devices[p.id] = { hash: hash_(key), name: req.name, pub: req.pub, kind: req.kind || 'pc', t: Date.now(), last: Date.now(), sheet: true };
  devicesWrite_(devices);
  delete pending[p.id];
  props.setProperty('PENDING', JSON.stringify(pending));
  sh.getRange(row, 5).setValue('Allowed ' + Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'd MMM yyyy'));
  return { key: key, device: p.id, title: title_() };
}

/* which device is asking: the first one or one you added. A disconnected device is refused at once,
   and one you unticked (or whose row you deleted) in the sheet within 5 minutes. */
function whoIs_(given, check) {
  if (!given || String(given).length < 20 || String(given).length > 200) return failed_();
  const props = PropertiesService.getScriptProperties();
  const h = hash_(given);
  const devices = devicesRead_();
  let who = same_(h, props.getProperty('KEY_HASH')) ? 'main' : null;
  Object.keys(devices).forEach(k => { if (same_(devices[k].hash, h)) who = who || k; });   // every key is compared, found or not
  if (!who) return failed_();
  if (who === 'main') return who;
  const cache = CacheService.getScriptCache();
  if (check || !cache.get('ALLOW_' + who)) {
    const sh = ss_() && ss_().getSheetByName(DEVICES_TAB);
    const row = sh ? deviceRow_(sh, who) : 0;
    const unticked = row && sh.getRange(row, 4).getValue() !== true;
    if (unticked || (sh && !row && devices[who].sheet)) {      // unticked in the sheet, or its row deleted
      delete devices[who]; devicesWrite_(devices);
      props.deleteProperty('WRAP_' + who);
      if (row) sh.getRange(row, 5).setValue('Disconnected');
      return failed_();
    }
    cache.put('ALLOW_' + who, '1', 300);
  }
  if (Date.now() - (devices[who].last || 0) > 3600000) { devices[who].last = Date.now(); devicesWrite_(devices); }
  return who;
}

function failed_() {
  const limit = tries_('KEY_TRIES', KEY_TRIES, 10);
  limit.add();
  if (limit.over) Utilities.sleep(2000);      // someone is guessing: every wrong try now costs them time
  return null;
}

function devicesList_(p) {
  const devices = devicesRead_();
  const list = Object.keys(devices).map(id => ({ id: id, name: devices[id].name, kind: devices[id].kind || 'pc', added: devices[id].t || 0, last: devices[id].last || 0 }));
  const props = PropertiesService.getScriptProperties();
  return { devices: list, me: p.device, totp: !!props.getProperty('TOTP'), recovery_left: JSON.parse(props.getProperty('RECOVERY') || '[]').length };
}

/* disconnecting a device needs a code when codes are on, so a stolen device can't throw the others out */
function revokeDevice_(p) {
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty('TOTP') && !codeOk_(props, p.code)) return { error: 'That code isn\'t right.', code: 'bad_code' };
  const devices = devicesRead_();
  if (!devices[p.id]) return { error: 'That device isn\'t connected.' };
  delete devices[p.id];
  devicesWrite_(devices);
  props.deleteProperty('WRAP_' + p.id);
  const sh = ss_() && ss_().getSheetByName(DEVICES_TAB), row = deviceRow_(sh, p.id);
  if (row) { sh.getRange(row, 4).setValue(false); sh.getRange(row, 5).setValue('Disconnected'); }
  return { ok: true };
}

/* lock everyone out: every key stops working, and the device asking becomes the only one (with a new key) */
function lockdown_(p) {
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty('TOTP') && !codeOk_(props, p.code)) return { error: 'That code isn\'t right.', code: 'bad_code' };
  Object.keys(props.getProperties()).forEach(k => { if (k.indexOf('WRAP_') === 0 || k.indexOf('STATE_') === 0) props.deleteProperty(k); });
  ['DEVICES', 'PENDING', 'KEY'].forEach(k => props.deleteProperty(k));
  const fresh = newKey_();
  props.setProperty('KEY_HASH', hash_(fresh));
  return { ok: true, key: fresh, device: 'main' };
}

/* ---------- authenticator codes (TOTP, RFC 6238: 30 seconds, 6 digits, SHA-1, like Google Authenticator) ---------- */
function base32_(text) {
  const abc = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567', out = [];
  let bits = 0, value = 0;
  String(text).replace(/=+$/, '').toUpperCase().split('').forEach(ch => {
    const i = abc.indexOf(ch);
    if (i < 0) throw new Error('Not a valid secret.');
    value = (value << 5) | i; bits += 5;
    if (bits >= 8) { out.push(((value >>> (bits - 8)) & 255) - (((value >>> (bits - 8)) & 255) > 127 ? 256 : 0)); bits -= 8; }
  });
  return out;
}

function totpAt_(secret, step) {
  const msg = [0, 0, 0, 0, 0, 0, 0, 0];
  let n = step;
  for (let i = 7; i >= 0; i--) { const b = n % 256; msg[i] = b > 127 ? b - 256 : b; n = Math.floor(n / 256); }
  const mac = Utilities.computeHmacSignature(Utilities.MacAlgorithm.HMAC_SHA_1, msg, base32_(secret)).map(b => (b + 256) % 256);
  const o = mac[19] & 15;
  const num = ((mac[o] & 127) << 24) | (mac[o + 1] << 16) | (mac[o + 2] << 8) | mac[o + 3];
  return ('000000' + (num % 1000000)).slice(-6);
}

/* the code for now, or the one just before or after (clocks drift); a code works once */
function totpCheck_(props, code, secret) {
  secret = secret || props.getProperty('TOTP');
  if (!secret || !/^\d{6}$/.test(String(code))) return false;
  const now = Math.floor(Date.now() / 30000), last = Number(props.getProperty('TOTP_LAST') || 0);
  for (let d = -1; d <= 1; d++) {
    if (now + d > last && same_(totpAt_(secret, now + d), code)) { props.setProperty('TOTP_LAST', String(now + d)); return true; }
  }
  return false;
}

function codeOk_(props, code) {
  const limit = tries_('PAIR_TRIES', PAIR_TRIES, 15);
  if (limit.over) return false;
  if (totpCheck_(props, String(code || '').replace(/\s/g, ''))) return true;
  limit.add();
  return false;
}

/* turning codes on (or moving them to a new phone): the app sends a new secret, then a code from it proves the
   authenticator has it; changing codes that are already on also needs a code from the old ones */
function totpSetup_(p) {
  const props = PropertiesService.getScriptProperties();
  if (!/^[A-Z2-7]{32}$/.test(String(p.secret || ''))) return { error: 'Not a valid secret.' };
  if (props.getProperty('TOTP') && !codeOk_(props, p.code)) return { error: 'Enter a code from your current authenticator first.', code: 'bad_code' };
  CacheService.getScriptCache().put('TOTP_NEW_' + p.device, String(p.secret), 900);
  return { ok: true };
}

function totpConfirm_(p) {
  const props = PropertiesService.getScriptProperties();
  const secret = CacheService.getScriptCache().get('TOTP_NEW_' + p.device);
  if (!secret) return { error: 'That took too long. Start again.' };
  const limit = tries_('PAIR_TRIES', PAIR_TRIES, 15);
  if (limit.over) return { error: 'Too many wrong codes. Wait 15 minutes and try again.', code: 'locked' };
  props.deleteProperty('TOTP_LAST');
  if (!totpCheck_(props, String(p.code || '').replace(/\s/g, ''), secret)) { limit.add(); return { error: 'That code isn\'t right. Check your phone\'s clock is set automatically.', code: 'bad_code' }; }
  const hashes = (p.recovery || []).filter(h => /^[0-9a-f]{64}$/.test(String(h))).slice(0, 8);
  if (hashes.length !== 8) return { error: 'Recovery codes are missing.' };
  props.setProperty('TOTP', secret);
  props.setProperty('RECOVERY', JSON.stringify(hashes));
  CacheService.getScriptCache().remove('TOTP_NEW_' + p.device);
  return { ok: true };
}

/* account keys travel sealed: a device posts the sealing key wrapped for a new device's public key */
function stateGet_(device) {
  const props = PropertiesService.getScriptProperties();
  const devices = devicesRead_();
  const wanted = Object.keys(devices).filter(id => id !== device && devices[id].pub && !props.getProperty('WRAP_' + id))
    .map(id => ({ id: id, pub: devices[id].pub, name: devices[id].name }));
  return { state: stateRead_(), keys_wanted: wanted, wrapped: device !== 'main' ? (props.getProperty('WRAP_' + device) || '') : '' };
}

function wrapFor_(p) {
  const devices = devicesRead_();
  if (!devices[p.id] || !p.blob) return { error: 'Unknown device.' };
  PropertiesService.getScriptProperties().setProperty('WRAP_' + p.id, String(p.blob).slice(0, 2000));
  return { ok: true };
}

/* ---------- Export to sheet: your library written into the Games, Playthroughs and Books tabs ---------- */
/* rows are matched by name; only cells that differ are written, cells the sheet fills in itself are left alone,
   missing rows are added at the end, and nothing is deleted. */
function sheetWrite_(p) {
  const sh = sheetFor_(p.tab);
  const h = headerRow_(sh);
  const cols = sh.getLastColumn();
  const headers = sh.getRange(h, 1, 1, cols).getDisplayValues()[0];
  const want = (p.headers || []).map(String);
  const last = sh.getLastRow();
  const n = Math.max(0, last - h);
  const shown = n ? sh.getRange(h + 1, 1, n, cols).getDisplayValues() : [];
  const forms = n ? sh.getRange(h + 1, 1, n, cols).getFormulas() : [];
  const where = {};
  shown.forEach((r, i) => { const k = String(r[0]).trim().toLowerCase(); if (k && !(k in where)) where[k] = i; });
  let changed = 0, added = 0;
  const used = {};
  (p.rows || []).slice(0, 20000).forEach(values => {
    const name = String(values[0] || '').trim();
    if (!name) return;
    const key = name.toLowerCase();
    let i = p.tab === 'plays' ? undefined : where[key];
    if (p.tab === 'plays') {       // replays share a name: the first one not matched yet
      for (let r = 0; r < shown.length; r++) if (!used[r] && String(shown[r][0]).trim().toLowerCase() === key) { i = r; break; }
    }
    if (i !== undefined) used[i] = true;
    const row = i === undefined ? null : h + 1 + i;
    const changes = {};
    want.forEach((header, c) => {
      const at = headers.indexOf(header);
      if (at < 0) return;
      const v = values[c] === undefined || values[c] === null ? '' : String(values[c]);
      if (row && (forms[i][at] || String(shown[i][at]) === v)) return;
      if (!row && v === '') return;
      changes[header] = v === 'TRUE' ? true : v === 'FALSE' ? false : v;
    });
    if (row) { if (Object.keys(changes).length) { write_(sh, row, h, changes, [], want); changed++; } }
    else { add_({ tab: p.tab, values: changes, grow: want }); added++; }
  });
  return { ok: true, changed: changed, added: added };
}

/* your own covers and ambience track, in a private folder in your Drive */
function live_(it) {      // Drive also lists files (and folders) in the bin: skip those
  while (it.hasNext()) { const f = it.next(); if (!f.isTrashed()) return f; }
  return null;
}

function filesFolder_() {
  return live_(DriveApp.getFoldersByName('Masterlog (app files)')) || DriveApp.createFolder('Masterlog (app files)');
}

/* library sync files (ml-…) are sealed text, rewritten in place: no copy left in the bin on every save */
function synced_(name) { return name.indexOf('ml-') === 0; }

function filePut_(p) {
  const name = String(p.name || '').replace(/[^A-Za-z0-9._-]/g, '').slice(0, 80);
  if (!name || !p.data) return { error: 'Nothing to save.' };
  const folder = filesFolder_();
  if (synced_(name)) {
    const data = String(p.data);
    if (!/^[A-Za-z0-9+/=]+$/.test(data)) return { error: 'Nothing to save.' };
    const f = live_(folder.getFilesByName(name));
    if (f) f.setContent(data); else folder.createFile(name, data, 'text/plain');
    return { ok: true };
  }
  const old = folder.getFilesByName(name);
  while (old.hasNext()) { const f = old.next(); if (!f.isTrashed()) f.setTrashed(true); }
  const blob = Utilities.newBlob(Utilities.base64Decode(p.data), p.mime || 'application/octet-stream', name);
  folder.createFile(blob);
  return { ok: true };
}

function fileGet_(p) {
  const name = String(p.name || '').replace(/[^A-Za-z0-9._-]/g, '').slice(0, 80);
  const f = name && live_(filesFolder_().getFilesByName(name));
  if (!f) return { error: 'No such file.' };
  return { data: synced_(name) ? f.getBlob().getDataAsString() : Utilities.base64Encode(f.getBlob().getBytes()) };
}

/* ---------- updating itself: new code from your Masterlog, same web app link ---------- */
function api_(method, path, body) {
  const res = UrlFetchApp.fetch('https://script.googleapis.com/v1/projects/' + ScriptApp.getScriptId() + path, {
    method: method, contentType: 'application/json', muteHttpExceptions: true,
    headers: { Authorization: 'Bearer ' + ScriptApp.getOAuthToken() },
    payload: body ? JSON.stringify(body) : undefined,
  });
  const out = JSON.parse(res.getContentText() || '{}');
  if (res.getResponseCode() >= 300) {
    const msg = (out.error && out.error.message) || ('HTTP ' + res.getResponseCode());
    if (/has not been used|is disabled|not enabled/i.test(msg)) throw new Error('Turn on the Apps Script API: open script.google.com → Settings → Google Apps Script API → On.');
    if (/insufficient|scope/i.test(msg)) throw new Error('The script needs the manifest from Masterlog (Settings → Sheet & sources) to update itself.');
    throw new Error(msg);
  }
  return out;
}

function selfUpdate_(p) {
  const code = String(p.code || '');
  if (code.indexOf('Masterlog connection') < 0 || code.indexOf('function route_') < 0) throw new Error('That isn\'t a Masterlog connection script.');
  const content = api_('get', '/content');
  let replaced = false;
  const files = (content.files || []).map(f => {
    if (f.type === 'SERVER_JS' && !replaced && (String(f.source).indexOf('Masterlog connection') >= 0 || (content.files || []).filter(x => x.type === 'SERVER_JS').length === 1)) {
      replaced = true;
      return { name: f.name, type: f.type, source: code };
    }
    return { name: f.name, type: f.type, source: f.source };
  });
  if (!replaced) files.push({ name: 'Masterlog', type: 'SERVER_JS', source: code });
  api_('put', '/content', { files: files });
  const version = api_('post', '/versions', { description: 'Masterlog connection ' + (p.version || '') });
  const url = ScriptApp.getService().getUrl() || '';
  const deps = (api_('get', '/deployments').deployments || []).filter(d => (d.entryPoints || []).some(e => e.entryPointType === 'WEB_APP'));
  const mine = deps.find(d => d.entryPoints.some(e => e.webApp && url && (e.webApp.url === url || url.indexOf(d.deploymentId) >= 0))) || deps[0];
  if (!mine) throw new Error('No web app deployment found to update.');
  api_('put', '/deployments/' + mine.deploymentId, { deploymentConfig: {
    scriptId: ScriptApp.getScriptId(), versionNumber: version.versionNumber,
    manifestFileName: 'appsscript', description: 'Masterlog connection ' + (p.version || '') } });
  return { ok: true, version: p.version, scriptVersion: version.versionNumber };
}
