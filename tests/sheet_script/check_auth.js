// Script 11's guard: device keys as hashes, authenticator codes to add a device, recovery codes, disconnecting,
// locking everyone out, and a script with no sheet at all (how a friend sets up their own). Usage: node check_auth.js
const assert = require("assert"), crypto = require("crypto");
const { load } = require("./fake_sheets");

let T = Date.UTC(2026, 11, 5, 12, 0, 0);
class FakeDate extends Date { constructor(...a) { super(...(a.length ? a : [T])); } static now() { return T; } }
const props = {};
const gs = load(null, undefined, { props, Date: FakeDate });
const call = p => JSON.parse(gs.respond_(p).text);

function b32(buf) { const abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; let bits = "", out = ""; for (const b of buf) bits += b.toString(2).padStart(8, "0"); for (let i = 0; i + 5 <= bits.length; i += 5) out += abc[parseInt(bits.slice(i, i + 5), 2)]; return out; }
function unb32(s) { const abc = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"; let bits = ""; for (const c of s) bits += abc.indexOf(c).toString(2).padStart(5, "0"); const out = []; for (let i = 0; i + 8 <= bits.length; i += 8) out.push(parseInt(bits.slice(i, i + 8), 2)); return Buffer.from(out); }
function totp(secret, t = T) {
  const msg = Buffer.alloc(8); msg.writeBigUInt64BE(BigInt(Math.floor(t / 30000)));
  const mac = crypto.createHmac("sha1", unb32(secret)).update(msg).digest(), o = mac[19] & 15;
  return String(((mac.readUInt32BE(o) & 0x7fffffff) % 1000000)).padStart(6, "0");
}
const sha = s => crypto.createHash("sha256").update(s).digest("hex");

// RFC 6238's own test vector (SHA-1, 8 digits cut to 6): T = 59 s → 94287082 → 287082
assert.strictEqual(gs.totpAt_(b32(Buffer.from("12345678901234567890")), 1), "287082");

// a script on its own (no sheet): the first device becomes the main one
let hello = call({ action: "hello" });
assert.deepStrictEqual([hello.script, hello.sheet, hello.totp], [11, false, false]);
const main = call({ action: "pair", name: "Main PC", pub: "x" });
assert.ok(main.key && main.device === "main");
assert.ok(!JSON.stringify(props).includes(main.key), "keys are kept only as hashes");
assert.strictEqual(call({ action: "read", key: main.key }).nosheet, true);
// without codes and without a sheet there's no way in for a second device
assert.strictEqual(call({ action: "pair", name: "Laptop" }).code, "need_totp");

// turning authenticator codes on
const secret = b32(crypto.randomBytes(20));
const recovery = Array.from({ length: 8 }, () => b32(crypto.randomBytes(7)).slice(0, 10));
assert.ok(call({ action: "totp_setup", key: main.key, secret }).ok);
assert.strictEqual(call({ action: "totp_confirm", key: main.key, code: "000000", recovery: recovery.map(sha) }).code, "bad_code");
assert.ok(call({ action: "totp_confirm", key: main.key, code: totp(secret), recovery: recovery.map(sha) }).ok);
assert.strictEqual(call({ action: "hello" }).totp, true);

// adding a device: no code, a wrong code, then the right one
assert.strictEqual(call({ action: "pair", name: "Laptop" }).need_code, true);
assert.strictEqual(call({ action: "pair", name: "Laptop", code: "123456" }).code, "bad_code");
T += 30000;
const laptop = call({ action: "pair", name: "Laptop", pub: "p", code: totp(secret) });
assert.ok(laptop.key, JSON.stringify(laptop));
assert.strictEqual(call({ action: "pair", name: "Again", code: totp(secret) }).code, "bad_code", "a code works once");
assert.ok(call({ action: "devices", key: laptop.key }).devices.some(d => d.name === "Laptop"));
// a recovery code works once
const phone = call({ action: "pair", name: "iPhone", kind: "phone", code: recovery[0] });
assert.ok(phone.key && phone.recovery_left === 7);
assert.strictEqual(call({ action: "pair", name: "iPhone 2", code: recovery[0] }).code, "bad_code");

// wrong codes are limited (5 per 15 minutes for everyone), even the right one waits
for (let i = 0; i < 4; i++) call({ action: "pair", name: "Thief", code: "000000" });
T += 30000;
assert.strictEqual(call({ action: "pair", name: "Thief", code: totp(secret) }).code, "locked");

// disconnecting needs a code; the device's key stops working at once
const gs2 = load(null, undefined, { props, Date: FakeDate });     // a fresh cache: the 15 minutes are over
const call2 = p => JSON.parse(gs2.respond_(p).text);
assert.strictEqual(call2({ action: "device_revoke", key: main.key, id: phone.device, code: "000000" }).code, "bad_code");
T += 30000;
assert.ok(call2({ action: "device_revoke", key: main.key, id: phone.device, code: totp(secret) }).ok);
assert.strictEqual(call2({ action: "state_get", key: phone.key }).code, "auth");
assert.ok(call2({ action: "state_get", key: laptop.key }).state);

// guessing keys: after many wrong ones, every answer is slowed down
for (let i = 0; i < 55; i++) call2({ action: "state_get", key: "f".repeat(64) });
assert.ok(gs2.slept > 0);
// no key in a link: a GET only says hello
assert.strictEqual(JSON.parse(gs2.doGet({ parameter: { action: "devices", key: laptop.key } }).text).script, 11);

// lock everyone out: only the device that asked stays, with a new key
T += 30000;
const gs3 = load(null, undefined, { props, Date: FakeDate }), call3 = p => JSON.parse(gs3.respond_(p).text);
const locked = call3({ action: "lockdown", key: laptop.key, code: totp(secret) });
assert.ok(locked.key);
assert.strictEqual(call3({ action: "state_get", key: laptop.key }).code, "auth");
assert.strictEqual(call3({ action: "state_get", key: main.key }).code, "auth");
assert.ok(call3({ action: "state_get", key: locked.key }).state);
// a device that isn't your first one can't rewrite the script without a code
T += 30000;
const phone2 = call3({ action: "pair", name: "Phone", pub: "z", code: totp(secret) });
assert.ok(phone2.key && phone2.device !== "main");
assert.strictEqual(call3({ action: "self_update", key: phone2.key, source: "x" }).code, "not_main");
// after resetConnection in the editor, even the first device back needs a code (nobody can grab the main key)
gs3.resetConnection();
assert.strictEqual(call3({ action: "pair", name: "Stranger", pub: "s" }).need_code, true);
assert.strictEqual(call3({ action: "pair", name: "Stranger", pub: "s", code: "000000" }).code, "bad_code");
T += 30000;
const back = call3({ action: "pair", name: "Main PC", pub: "x", code: totp(secret) });
assert.ok(back.key && back.device === "main");

// a script from before 2.1 kept keys as they were: moved to hashes, and they keep working
const old = { KEY: "a".repeat(64), DEVICES: JSON.stringify({ d1: { key: "b".repeat(64), name: "Deck" } }) };
const gs4 = load(null, undefined, { props: old, Date: FakeDate }), call4 = p => JSON.parse(gs4.respond_(p).text);
assert.ok(call4({ action: "state_get", key: "a".repeat(64) }).state);
assert.ok(call4({ action: "state_get", key: "b".repeat(64) }).state);
assert.ok(!old.KEY && !old.DEVICES.includes("b".repeat(64)) && old.KEY_HASH);
// sync files: rewritten in place, and a stale copy in the bin is never read back
const drive = [], gs5 = load(null, undefined, { props: {}, Date: FakeDate, drive }), call5 = p => JSON.parse(gs5.respond_(p).text);
const k5 = call5({ action: "pair", name: "PC", pub: "x" }).key;
drive.push({ name: "ml-sync-pc.bin", data: Buffer.from("OLD"), isTrashed: () => true, getBlob: () => ({ getDataAsString: () => "OLD" }) });
assert.ok(call5({ action: "file_put", key: k5, name: "ml-sync-pc.bin", data: "QUJD" }).ok);
assert.ok(call5({ action: "file_put", key: k5, name: "ml-sync-pc.bin", data: "REVG" }).ok);
assert.strictEqual(drive.filter(f => f.name === "ml-sync-pc.bin").length, 2, "one live copy, rewritten; the old binned one untouched");
assert.strictEqual(call5({ action: "file_get", key: k5, name: "ml-sync-pc.bin" }).data, "REVG");
assert.ok(call5({ action: "file_put", key: k5, name: "ml-sync-pc.bin", data: "<script>" }).error);
assert.strictEqual(call5({ action: "file_get", key: k5, name: "ml-sync-gone.bin" }).error, "No such file.");
// other files (covers, logos) still go in as bytes and come back as base64
assert.ok(call5({ action: "file_put", key: k5, name: "cover-1.png", data: "AAAA", mime: "image/png" }).ok);
assert.ok(call5({ action: "file_put", key: k5, name: "cover-1.png", data: "BBBB", mime: "image/png" }).ok);
assert.strictEqual(call5({ action: "file_get", key: k5, name: "cover-1.png" }).data, "BBBB");
// without codes, a device you allowed in the sheet is cut off soon after you untick it, or delete its row
{
  const { Sheet } = require("./fake_sheets");
  const book = {}, pcs = new Sheet(book, "Masterlog PCs", 50, 6);
  pcs.hideColumns = () => {}; book["Masterlog PCs"] = pcs;
 
  const gs6 = load(book, undefined, { props: {}, Date: FakeDate }), call6 = p => JSON.parse(gs6.respond_(p).text);
  const tick = (row, v) => { pcs.cell(row, 4).value = v; };
  call6({ action: "pair", name: "PC", pub: "x" });
  for (const kind of ["untick", "delete"]) {
    const asked = call6({ action: "pair", name: "Laptop", pub: "y" });
    const row = pcs.getLastRow();
    tick(row, true);
    const key = call6({ action: "device_poll", id: asked.pending }).key;
    assert.ok(key && call6({ action: "state_get", key }).state);
    if (kind === "untick") tick(row, false); else for (let c = 1; c <= 6; c++) pcs.cell(row, c).value = "";
    assert.ok(call6({ action: "state_get", key }).state, "still in for up to 5 minutes (the sheet is checked every 5)");
    const id = Object.keys(JSON.parse(gs6.PropertiesService.getScriptProperties().getProperty("DEVICES")))[0];
    gs6.CacheService.getScriptCache().remove("ALLOW_" + id);       // 5 minutes later
    assert.strictEqual(call6({ action: "state_get", key }).code, "auth", kind);
  }
}
console.log("script 11 guard: all good");
