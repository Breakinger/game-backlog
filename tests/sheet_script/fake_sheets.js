// A small stand-in for Google Sheets, enough to run connect.gs: cells with values, formulas and data validation.
// Like the real thing, a strict dropdown refuses values it doesn't list, and a new column copies its neighbour's rules.
const fs = require("fs"), vm = require("vm");

const T = { CHECKBOX: "CHECKBOX", VALUE_IN_LIST: "VALUE_IN_LIST", VALUE_IN_RANGE: "VALUE_IN_RANGE" };
class Rule {
  constructor(type, values) { this.type = type; this.values = values; }
  getCriteriaType() { return this.type; }
  getCriteriaValues() { return this.values; }
}
const colName = c => { let s = ""; for (; c > 0; c = Math.floor((c - 1) / 26)) s = String.fromCharCode(65 + (c - 1) % 26) + s; return s; };

class Sheet {
  constructor(book, name, rows, cols) {
    this.book = book; this.name = name; this.rows = rows; this.cols = cols; this.cells = {};
  }
  cell(r, c) { const k = r + ":" + c; return this.cells[k] || (this.cells[k] = { value: "", formula: "", rule: null }); }
  getName() { return this.name; }
  getMaxRows() { return this.rows; }
  getLastRow() { let last = 0; for (const k in this.cells) { const [r] = k.split(":").map(Number); if (this.cells[k].value !== "" && r > last) last = r; } return last; }
  getLastColumn() { let last = 0; for (const k in this.cells) { const [, c] = k.split(":").map(Number); if (this.cells[k].value !== "" && c > last) last = c; } return last; }
  getRange(a, b, n = 1, m = 1) {
    if (typeof a === "string") {   // 'A3:A' (open-ended) or 'A3:A30'
      const x = /^([A-Z]+)(\d+):([A-Z]+)(\d*)$/.exec(a), col = s => [...s].reduce((t, ch) => t * 26 + ch.charCodeAt(0) - 64, 0);
      const r0 = +x[2], r1 = x[4] ? +x[4] : this.rows;
      return new Range(this, r0, col(x[1]), r1 - r0 + 1, col(x[3]) - col(x[1]) + 1, !x[4]);
    }
    return new Range(this, a, b, n, m);
  }
  insertColumnAfter(c) {
    const moved = {};
    for (const k in this.cells) { const [r, cc] = k.split(":").map(Number); moved[(r) + ":" + (cc > c ? cc + 1 : cc)] = this.cells[k]; }
    this.cells = moved; this.cols++;
    for (let r = 1; r <= this.rows; r++) { const left = this.cells[r + ":" + c]; this.cell(r, c + 1).rule = left ? left.rule : null; }
  }
  insertRowAfter(r) { this.rows++; for (let c = 1; c <= this.cols; c++) this.cell(this.rows, c).rule = this.cell(r, c).rule; }
}

class Range {
  constructor(sh, r, c, n, m, open) { Object.assign(this, { sh, r, c, m, open }); this.rowsAsked = n; }
  get n() { return this.open ? this.sh.rows - this.r + 1 : this.rowsAsked; }   // 'A3:A' grows with the sheet
  each(fn) { const out = []; for (let i = 0; i < this.n; i++) { const row = []; for (let j = 0; j < this.m; j++) row.push(fn(this.sh.cell(this.r + i, this.c + j), i, j)); out.push(row); } return out; }
  getSheet() { return this.sh; }
  getColumn() { return this.c; }
  getRow() { return this.r; }
  getLastRow() { return this.open ? Infinity : this.r + this.n - 1; }
  getA1Notation() { return colName(this.c) + this.r + ":" + colName(this.c + this.m - 1) + (this.open ? "" : this.r + this.n - 1); }
  getCell(i, j) { return new Range(this.sh, this.r + i - 1, this.c + j - 1, 1, 1); }
  getValues() { return this.each(x => x.value); }
  getValue() { return this.sh.cell(this.r, this.c).value; }
  insertCheckboxes() { return this; }
  getDisplayValues() { return this.each(x => x.value === true ? "TRUE" : x.value === false ? "FALSE" : String(x.value)); }
  getDisplayValue() { return this.getDisplayValues()[0][0]; }
  getFormulas() { return this.each(x => x.formula); }
  getFormula() { return this.sh.cell(this.r, this.c).formula; }
  getDataValidations() { return this.each(x => x.rule); }
  getDataValidation() { return this.sh.cell(this.r, this.c).rule; }
  setDataValidation(rule) { this.each(x => { x.rule = rule; }); return this; }
  clearDataValidations() { return this.setDataValidation(null); }
  clearContent() { this.each(x => { x.value = ""; x.formula = ""; }); return this; }
  setNumberFormat() { return this; }
  setFontWeight() { return this; }
  setFormula(f) { const x = this.sh.cell(this.r, this.c); x.formula = f; return this; }
  setValues(rows) { rows.forEach((row, i) => row.forEach((v, j) => new Range(this.sh, this.r + i, this.c + j).setValue(v))); return this; }
  copyTo() { return this; }
  setValue(v) {
    const x = this.sh.cell(this.r, this.c), rule = x.rule, a1 = colName(this.c) + this.r;
    if (rule && v !== "") {
      const allowed = rule.type === T.CHECKBOX ? [true, false]
        : rule.type === T.VALUE_IN_LIST ? rule.values[0]
        : rule.type === T.VALUE_IN_RANGE ? rule.values[0].getDisplayValues().map(r => r[0]).filter(String) : null;
      if (allowed && !allowed.includes(v))
        throw new Error(`The data you entered in cell ${a1} violates the data validation rules set on this cell. Please enter one of the following values: ${allowed.join(", ")}.`);
    }
    x.value = v; x.formula = ""; return this;
  }
}

function load(book, source, opts = {}) {
  const props = opts.props || {};
  const cache = {};
  const crypto = require("crypto");
  const signed = buf => [...buf].map(b => (b > 127 ? b - 256 : b));
  const bytes = x => Buffer.from(Array.isArray(x) ? x.map(b => (b + 256) % 256) : String(x), Array.isArray(x) ? undefined : "utf8");
  // Drive, as Apps Script sees it: a name can match several files, and files in the bin are still listed
  const drive = opts.drive || [];
  const iter = list => { let i = 0; return { hasNext: () => i < list.length, next: () => list[i++] }; };
  const file = (name, data) => { const f = { name, data, trashed: false, isTrashed: () => f.trashed, setTrashed(v) { f.trashed = v; },
    setContent(t) { f.data = Buffer.from(String(t), "utf8"); }, getBlob: () => ({ getBytes: () => signed(f.data), getDataAsString: () => f.data.toString("utf8") }) }; drive.push(f); return f; };
  const folder = { isTrashed: () => false, getFilesByName: n => iter(drive.filter(f => f.name === n)),
    createFile: (a, data) => (typeof a === "string" ? file(a, Buffer.from(String(data), "utf8")) : file(a.name, a.bytes)) };
  const ctx = {
    console,
    Date: opts.Date || Date,
    DriveApp: { getFoldersByName: () => iter([folder]), createFolder: () => folder },
    Utilities: {
      DigestAlgorithm: { SHA_256: "sha256" }, MacAlgorithm: { HMAC_SHA_1: "sha1" }, Charset: { UTF_8: "utf8" },
      getUuid: () => crypto.randomUUID(),
      computeDigest: (alg, text) => signed(crypto.createHash(alg).update(String(text), "utf8").digest()),
      computeHmacSignature: (alg, value, key) => signed(crypto.createHmac(alg, bytes(key)).update(bytes(value)).digest()),
      formatDate: d => d.toISOString().slice(0, 10), sleep: () => { ctx.slept = (ctx.slept || 0) + 1; },
      base64Encode: b => bytes(b).toString("base64"), base64Decode: s => signed(Buffer.from(s, "base64")),
      newBlob: (data, mime, name) => ({ name, bytes: bytes(data) }),
    },
    CacheService: { getScriptCache: () => ({ get: k => (k in cache ? cache[k] : null), put: (k, v) => { cache[k] = String(v); }, remove: k => { delete cache[k]; } }) },
    LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
    Session: { getScriptTimeZone: () => "UTC" },
    SpreadsheetApp: {
      DataValidationCriteria: T,
      CopyPasteType: { PASTE_FORMAT: "f", PASTE_DATA_VALIDATION: "v" },
      getActive: () => (book ? { getName: () => "Backlog", getSheetByName: n => book[n] || null } : null),
      newDataValidation: () => { let rule = null; const b = { requireCheckbox() { rule = new Rule(T.CHECKBOX, []); return b; }, requireValueInRange(r) { rule = new Rule(T.VALUE_IN_RANGE, [r, true]); return b; }, requireValueInList(l) { rule = new Rule(T.VALUE_IN_LIST, [l, true]); return b; }, setAllowInvalid() { return b; }, build() { return rule; } }; return b; },
      flush() {},
    },
    PropertiesService: { getScriptProperties: () => ({ getProperty: k => (k in props ? props[k] : null), setProperty(k, v) { props[k] = String(v); }, deleteProperty(k) { delete props[k]; }, getProperties: () => ({ ...props }), setProperties(o) { Object.assign(props, o); } }) },
    ContentService: { MimeType: { JSON: "json" }, createTextOutput: t => ({ text: t, setMimeType() { return this; } }) },
  };
  vm.createContext(ctx);
  vm.runInContext(source || fs.readFileSync(__dirname + "/../../app/ui/connect.gs", "utf8"), ctx);
  return ctx;
}

module.exports = { Sheet, Rule, T, load };
