// The import page: reads a file on this device, lets the person map its columns, and sends only the mapped rows.
// The file's bytes never leave the browser: the one request this script causes is the page's own form post, whose
// "rows" field holds the rows as import_entries takes them (kind, date and each kind's fields), the units chosen,
// the reasons rows were left out, the file lines of those rows and of the rows each sent row is made of (left_lines,
// row_lines, row_files, line_sets), and the mappings to save (headers and choices, never a value). No fetch, no XHR,
// no inline script. Every bound below is said to the person when it is hit.
(function () {
  "use strict";
  var LIMITS = {
    fileBytes: 20 * 1024 * 1024, // a file the page reads
    zipEntries: 40, // files a zip may hold
    expandedBytes: 50 * 1024 * 1024, // what a zip's files open to, together
    rows: 1000000, // rows of one table
    columns: 200,
    cellChars: 4096,
    cells: 20000000, // cells of every table together
    names: 300, // exercise or meal names listed for mapping
    setsRow: 1000, // sets one row of a sets column may stand for
    sets: 1000000, // sets every file together may stand for
    // One import is one send (P6): Spotter writes a large one in parts by itself. These are the server's own bounds
    // (import_file.ROWS, ITEMS and import_parts.ROWS_BYTES); a send past one is refused here with its numbers.
    sendRows: 200000, // rows one send holds
    sendItems: 500000, // sets and food entries one send holds, a set counted as its times
    rowsBytes: 8 * 1024 * 1024 // the rows field: 8 MiB, about 150,000 entries
  };
  var card = document.getElementById("import-file");
  var mapCard = document.getElementById("import-map");
  var sendForm = document.getElementById("import-send");
  var pasteForm = document.getElementById("import-paste");
  if (!card || !mapCard || !sendForm || !window.TextDecoder || !window.JSON) return;
  var picker = document.getElementById("import-pick");
  var drop = document.getElementById("import-drop");
  var status = document.getElementById("import-status");
  var problemLine = document.getElementById("import-problem");
  var saved = [], spotter = null;
  try { saved = JSON.parse(document.getElementById("import-saved").textContent) || []; } catch (e) { saved = []; }
  try { spotter = JSON.parse(document.getElementById("import-names").textContent); } catch (e) { spotter = null; }
  if (!spotter || !spotter.lift || !spotter.cardio || !spotter.lists) return;
  var LEFT = "-"; // a file's name whose rows the person leaves out (import_file.LEFT)
  // Stage 9, package PX-B: a file's name kept as the person's own exercise (sent in own, made at the preview).
  var OWN = "+";
  var OWN_LENGTH = 64; // an own exercise's name (migrations/exercise_v2.NAME_LENGTH)
  var NOTE_LENGTH = 2000; // an entry's notes (rules.text)
  var RECORDS_WORDS = { reps: "Weight and reps", time: "A time, as a hold", "distance and time": "A distance and a time, as a carry" };
  card.hidden = false;
  var plainHint = document.getElementById("paste-plain");
  var pasteUnits = document.getElementById("paste-units");
  if (plainHint) plainHint.textContent = "Paste rows with a first line of column names. They are read on this device too, and you say what each column is next.";
  if (pasteUnits) pasteUnits.hidden = true;

  // ------------------------------------------------------------ small pieces

  // A problem with what was read. whole: it stops every file (a bound of the archive); otherwise, inside a zip, only
  // the file it names is not imported, and the page says why.
  function Problem(message, whole) { this.message = message; this.whole = !!whole; }
  function problem(message, whole) { return new Problem(message, whole); }
  function el(tag, attrs, kids) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") node.textContent = attrs[k];
      else if (k === "hidden" || k === "checked" || k === "selected" || k === "required") node[k] = !!attrs[k];
      else node.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (kid) { if (kid) node.appendChild(typeof kid === "string" ? document.createTextNode(kid) : kid); });
    return node;
  }
  function say(text) { status.textContent = text; }
  function fail(text) {
    // While the mapping is shown, a problem is said beside its button, where the person is looking.
    var near = document.getElementById("import-map-problem");
    var line = near && !mapCard.hidden ? near : problemLine;
    [problemLine, near].forEach(function (p) { if (p) { p.textContent = ""; p.hidden = true; } });
    line.textContent = text;
    line.hidden = !text;
  }
  function norm(text) { return String(text == null ? "" : text).trim().toLowerCase(); }
  function count(n, one, many) { return n.toLocaleString("en-GB") + " " + (n === 1 ? one : many); }
  function utf8Length(text) { return new TextEncoder().encode(text).length; }
  function megabytes(n) { return (n / (1024 * 1024)).toFixed(1) + " MB"; }

  // ------------------------------------------------------------ reading a file

  // The encodings a file is read in: UTF-8, with its mark or without; UTF-16, by its mark or by the zero byte beside
  // each letter; else Windows-1252, what Excel's older CSV export writes. The encoding read is said beside the file. A
  // file none of them reads as text is refused with the reason, so nothing is ever shown as names that is not text.
  var NOT_TEXT = " is not text the page can read. The page reads UTF-8, UTF-16 and Windows-1252: export it again as UTF-8 CSV.";
  function utf16Order(bytes) {
    if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) return "utf-16le";
    if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) return "utf-16be";
    var n = Math.min(bytes.length, 4096) & ~1, even = 0, odd = 0;
    if (n < 4) return null;
    for (var i = 0; i < n; i += 2) { if (bytes[i] === 0) even++; if (bytes[i + 1] === 0) odd++; }
    if (odd / (n / 2) > 0.3 && even / (n / 2) < 0.05) return "utf-16le";
    if (even / (n / 2) > 0.3 && odd / (n / 2) < 0.05) return "utf-16be";
    return null;
  }
  function decode(bytes, name) {
    var text, encoding = "UTF-8", order = utf16Order(bytes);
    if (order) {
      try { text = new TextDecoder(order, { fatal: true }).decode(bytes); } catch (e) { throw problem(name + NOT_TEXT); }
      encoding = "UTF-16";
    } else {
      try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes); } catch (e) {
        text = new TextDecoder("windows-1252").decode(bytes);
        encoding = "Windows-1252";
        // bytes Windows-1252 has no letter for are read as control characters: never text
        if (/[\u0080-\u009f]/.test(text)) throw problem(name + NOT_TEXT);
      }
    }
    if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/.test(text)) throw problem(name + " holds data that is not text.");
    return { text: text, encoding: encoding };
  }

  // Read from the line of the first 12 that holds the most of one mark: a title line above the column names (My
  // weight log, or a blank line) does not choose it.
  function delimiterOf(text) {
    var first = "", most = -1;
    text.split(/\r?\n/, 12).forEach(function (line) {
      line = line.replace(/"[^"]*"/g, "");
      var top = Math.max(line.split("\t").length, line.split(",").length, line.split(";").length);
      if (top > most) { most = top; first = line; }
    });
    var tabs = first.split("\t").length, commas = first.split(",").length, semis = first.split(";").length;
    if (tabs > commas && tabs >= semis) return "\t";
    if (semis > commas) return ";";
    return ",";
  }

  // A cell longer than LIMITS.cellChars is read here: the bound holds only for a cell that would be sent (build).
  function parseDelimited(text, name, budget) {
    var delim = delimiterOf(text), rows = [], row = [], i = 0, n = text.length;
    // lines: each row's number as a spreadsheet numbers it (blank lines counted), so a row named to the person is found
    var lines = [], record = 0;
    function add(value) {
      row.push(value);
      if (row.length > LIMITS.columns) throw problem(name + " has more than " + LIMITS.columns + " columns.");
    }
    function close() {
      record++;
      if (row.length > 1 || row[0] !== "") {
        rows.push(row);
        lines.push(record);
        budget.cells += row.length;
        if (rows.length > LIMITS.rows + 1) throw problem(name + " has more than " + count(LIMITS.rows, "row", "rows") + ". Export a shorter period.");
        if (budget.cells > LIMITS.cells) throw problem("These files hold more than " + count(LIMITS.cells, "cell", "cells") + " together. Export a shorter period.", true);
      }
      row = [];
    }
    while (i < n) {
      var value;
      if (text.charAt(i) === '"') {
        var parts = [], j = i + 1;
        for (;;) {
          var q = text.indexOf('"', j);
          if (q < 0) throw problem(name + ": a quote is opened and never closed.");
          parts.push(text.slice(j, q));
          if (text.charAt(q + 1) === '"') { parts.push('"'); j = q + 2; continue; }
          i = q + 1;
          break;
        }
        value = parts.join("");
        var after = text.charAt(i);
        if (i < n && after !== delim && after !== "\r" && after !== "\n") throw problem(name + ": text follows a closing quote.");
      } else {
        var k = i;
        while (k < n) {
          var c = text.charAt(k);
          if (c === delim || c === "\n" || c === "\r") break;
          k++;
        }
        value = text.slice(i, k);
        i = k;
      }
      add(value);
      if (i >= n) { close(); break; }
      var ch = text.charAt(i);
      if (ch === delim) {
        i++;
        if (i >= n) { add(""); close(); }
        continue;
      }
      if (ch === "\r") i++;
      if (text.charAt(i) === "\n") i++;
      close();
    }
    if (!rows.length) throw problem(name + " is empty.");
    // Lines above the column names, a title or a note with fewer cells than the rows below: passed over, and said
    // beside the file (above), never read as the column names.
    var above = [];
    var widths = rows.slice(0, 60).map(filled), common = mostOf(widths);
    while (above.length < 10 && rows.length > 1 && filled(rows[0]) < common && filled(rows[0]) <= Math.max(1, Math.floor(common / 2))) {
      above.push(rows[0].filter(function (c) { return String(c).trim(); }).join(" ").slice(0, 80));
      rows.shift(); lines.shift();
    }
    // A first line is column names only if it looks like them: every cell a name, none a date, a number (with or
    // without a unit beside it) or a time, and no cell empty where the rows below hold values. Otherwise the file has
    // no header row: its columns are named by place, and none of its values is ever sent as a column name. Its saved
    // mapping is keyed by each column's place and the kind of its values (signature), never by a cell's text.
    if (!headerLike(rows)) {
      var named = rows[0].map(function (_, c) { return "Column " + (c + 1); });
      var table = { name: name, format: "csv", headerless: true, rows: rows, headers: named, lines: lines, above: above, delimiter: delim };
      table.signature = named.map(function (h, c) { return h + ": " + valueKind(rows, c); });
      return table;
    }
    // The column names repeated inside the file (two exports joined): each such line is left out, counted, and the
    // first 10 of them named by their line (repeatLines).
    var headers = rows[0].map(function (h) { return h.trim(); }), body = [], bodyLines = [], repeats = 0, repeatLines = [];
    for (var r = 1; r < rows.length; r++) {
      if (rows[r].length === headers.length && rows[r].every(function (c, k) { return norm(c) === norm(headers[k]); })) {
        repeats++;
        if (repeatLines.length < 10) repeatLines.push(lines[r]);
        continue;
      }
      body.push(rows[r]); bodyLines.push(lines[r]);
    }
    return { name: name, format: "csv", headers: headers, rows: body, lines: bodyLines, above: above, repeats: repeats, repeatLines: repeatLines, delimiter: delim };
  }
  function filled(row) { return row.filter(function (c) { return String(c).trim() !== ""; }).length; }
  function mostOf(list) { // the value the list holds most often, the larger on a tie
    var seen = Object.create(null), best = 0;
    list.forEach(function (v) { seen[v] = (seen[v] || 0) + 1; if (seen[v] > (seen[best] || 0) || (seen[v] === seen[best] && v > best)) best = v; });
    return best;
  }

  function headerLike(rows) {
    var first = rows[0], below = rows.slice(1, 51);
    if (first.some(looksLikeData)) return false;
    return !first.some(function (cell, k) {
      return !String(cell).trim() && below.some(function (r) { return String(r[k] == null ? "" : r[k]).trim() !== ""; });
    });
  }
  function isAmount(v) { // a number, alone or with a unit beside it: 80, 80.5 kg, 80kg, +120, 45s
    var m = /^([-+]?\d+(?:[.,]\d+)?)\s*([a-z%\/.]*)$/i.exec(String(v).trim());
    return !!m && (!m[2] || own(NAME_UNITS, m[2].toLowerCase()) !== null);
  }
  function looksLikeData(cell) {
    var v = String(cell).trim();
    return !!v && (isAmount(v) || isDate(v) || clockSeconds(v) !== null || isTimeOfDay(v));
  }
  function valueKind(rows, col) { // a headerless column's kind, from its values: what its saved mapping is keyed by
    var values = [];
    for (var r = 0; r < rows.length && values.length < 200; r++) {
      var v = String(rows[r][col] == null ? "" : rows[r][col]).trim();
      if (v) values.push(v);
    }
    if (!values.length) return "empty";
    if (values.every(isDate)) return "a date";
    if (values.every(isAmount)) return "a number";
    return "text";
  }
  function isDate(v) { return Object.keys(FORMATS).some(function (f) { return parseDate(v, f, "utc") !== null; }); }

  function cellOf(value) {
    if (value === null || value === undefined) return "";
    if (typeof value === "string") return value;
    if (typeof value === "number" || typeof value === "boolean") return String(value);
    return JSON.stringify(value);
  }

  function readJson(text, name, budget) {
    var data;
    try { data = JSON.parse(text); } catch (e) { throw problem(name + " is not JSON that can be read."); }
    var list = Array.isArray(data) ? data : null;
    if (!list && data && typeof data === "object") {
      var lists = Object.keys(data).filter(function (k) { return Array.isArray(data[k]); });
      if (lists.length === 1) list = data[lists[0]];
      else if (lists.length > 1) throw problem(name + " holds more than one list of records, so the page cannot tell which one to read.");
    }
    if (!list) throw problem(name + " must hold a list of records, or an object holding one list.");
    if (list.length > LIMITS.rows) throw problem(name + " has more than " + count(LIMITS.rows, "record", "records") + ".");
    var headers = [], seen = Object.create(null);
    list.forEach(function (record) {
      if (!record || typeof record !== "object" || Array.isArray(record)) throw problem(name + ": each record must be an object of named values.");
      Object.keys(record).forEach(function (key) {
        if (!seen[key]) {
          seen[key] = true;
          headers.push(key);
          if (headers.length > LIMITS.columns) throw problem(name + " has more than " + LIMITS.columns + " named values.");
        }
      });
    });
    budget.cells += list.length * headers.length;
    if (budget.cells > LIMITS.cells) throw problem("These files hold more than " + count(LIMITS.cells, "cell", "cells") + " together.", true);
    return { name: name, format: "json", headers: headers, rows: list.map(function (record) {
      return headers.map(function (h) { return cellOf(own(record, h)); });
    }) };
  }

  function isZip(bytes) { return bytes.length >= 4 && bytes[0] === 0x50 && bytes[1] === 0x4b && bytes[2] === 0x03 && bytes[3] === 0x04; }

  function inflate(data, declared, name, budget, alive) {
    var stream = new Blob([data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
    var reader = stream.getReader(), chunks = [], total = 0;
    function next() {
      return reader.read().then(function (part) {
        if (!alive()) { reader.cancel(); throw problem("", true); } // a newer pick: this read stops here
        if (part.done) return;
        total += part.value.length;
        budget.expanded += part.value.length;
        if (total > declared || budget.expanded > LIMITS.expandedBytes) {
          reader.cancel();
          throw problem(name + " in this zip opens to more than it says, or past " + megabytes(LIMITS.expandedBytes) + ". It was not opened.", true);
        }
        chunks.push(part.value);
        return next();
      });
    }
    return next().then(function () {
      var out = new Uint8Array(total), at = 0;
      chunks.forEach(function (c) { out.set(c, at); at += c.length; });
      return out;
    }, function (e) {
      if (e instanceof Problem) throw e;
      throw problem(name + " in this zip could not be opened.");
    });
  }

  // A path inside a zip as Windows' own zips write it too (export\manifest.csv): every backslash read as a folder's
  // slash, before any name in it is matched.
  function zipPath(bytes, names) { return names.decode(bytes).replace(/\\/g, "/"); }

  function readZip(bytes, budget, alive) {
    if (typeof DecompressionStream !== "function") return Promise.reject(problem("This browser cannot open a zip. Unzip it and choose a CSV file."));
    var view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), end = -1;
    for (var p = bytes.length - 22; p >= Math.max(0, bytes.length - 65557); p--) {
      if (view.getUint32(p, true) === 0x06054b50) { end = p; break; }
    }
    if (end < 0) return Promise.reject(problem("This zip cannot be opened, and nothing was sent. Download it again, or choose a file inside it."));
    var total = view.getUint16(end + 10, true), at = view.getUint32(end + 16, true);
    if (total === 0xffff || at === 0xffffffff) return Promise.reject(problem("This zip is too large to open here."));
    // Every entry is listed from the zip's directory, but only the files the page reads are opened, and only they
    // count toward LIMITS.zipEntries. What a computer adds on its own (macOS's __MACOSX folder and .DS_Store, Windows'
    // Thumbs.db and desktop.ini) is passed over quietly; any other file the page does not read is counted and named
    // in one line (passed).
    var entries = [], passed = [], declared = 0, names = new TextDecoder("utf-8");
    for (var k = 0; k < total; k++) {
      if (at + 46 > bytes.length || view.getUint32(at, true) !== 0x02014b50) return Promise.reject(problem("This zip cannot be opened, and nothing was sent. Download it again, or choose a file inside it."));
      var flags = view.getUint16(at + 8, true), method = view.getUint16(at + 10, true);
      var packed = view.getUint32(at + 20, true), size = view.getUint32(at + 24, true);
      var nameLength = view.getUint16(at + 28, true), extra = view.getUint16(at + 30, true), note = view.getUint16(at + 32, true);
      var local = view.getUint32(at + 42, true);
      var name = zipPath(bytes.subarray(at + 46, at + 46 + nameLength), names);
      at += 46 + nameLength + extra + note;
      if (/\/$/.test(name)) continue;
      var short = name.split("/").pop(), folder = name.slice(0, name.length - short.length);
      if (systemFile(name) || readme(short)) continue;
      if (/\.zip$/i.test(name)) return Promise.reject(problem("This zip holds another zip (" + short + "). Open that one and choose its files."));
      if (!readable(short)) { passed.push(short); continue; }
      if (entries.length >= LIMITS.zipEntries) {
        var many = 0;
        for (var rest = k + 1, p2 = at; rest < total && p2 + 46 <= bytes.length && view.getUint32(p2, true) === 0x02014b50; rest++) {
          var n2 = zipPath(bytes.subarray(p2 + 46, p2 + 46 + view.getUint16(p2 + 28, true)), names);
          if (!/\/$/.test(n2) && !systemFile(n2) && !readme(n2.split("/").pop()) && readable(n2.split("/").pop())) many++;
          p2 += 46 + view.getUint16(p2 + 28, true) + view.getUint16(p2 + 30, true) + view.getUint16(p2 + 32, true);
        }
        return Promise.reject(problem("This zip holds " + (entries.length + 1 + many) + " files the page reads. The page opens zips of up to " + LIMITS.zipEntries + " such files: zip fewer together."));
      }
      if (flags & 1) return Promise.reject(problem("This zip is locked with a password (" + short + "). Export it again without one."));
      if (method !== 0 && method !== 8) return Promise.reject(problem(short + " in this zip is packed in a way the page cannot open."));
      if (packed === 0xffffffff || size === 0xffffffff) return Promise.reject(problem("This zip is too large to open here."));
      // A stored entry is its own bytes: what it holds is what it packs, so a size that differs is a lie, refused as a
      // deflated one is (inflate) before anything is read.
      if (method === 0 && packed > size) return Promise.reject(problem(short + " in this zip opens to more than it says. It was not opened.", true));
      if (method === 0 && packed < size) return Promise.reject(problem(short + " in this zip is cut short. It was not opened.", true));
      declared += size;
      if (declared > LIMITS.expandedBytes) return Promise.reject(problem("This zip opens to more than " + megabytes(LIMITS.expandedBytes) + ". Export a shorter period."));
      entries.push({ name: short, path: name, folder: folder, method: method, packed: packed, size: size, local: local });
    }
    var files = [];
    files.passed = passed;
    return entries.reduce(function (chain, entry) {
      return chain.then(function () {
        if (!alive()) throw problem("", true);
        var lp = entry.local;
        if (lp + 30 > bytes.length || view.getUint32(lp, true) !== 0x04034b50) throw problem("This zip cannot be opened, and nothing was sent. Download it again, or choose a file inside it.");
        var start = lp + 30 + view.getUint16(lp + 26, true) + view.getUint16(lp + 28, true);
        if (start + entry.packed > bytes.length) throw problem("This zip is cut short.");
        var data = bytes.subarray(start, start + entry.packed);
        var opened = entry.method === 0 ? Promise.resolve(data) : inflate(data, entry.size, entry.name, budget, alive);
        var where = { name: entry.name, path: entry.path, folder: entry.folder };
        return opened.then(function (out) {
          if (entry.method === 0) {
            budget.expanded += out.length;
            if (budget.expanded > LIMITS.expandedBytes) throw problem("This zip opens to more than " + megabytes(LIMITS.expandedBytes) + ".", true);
          }
          if (isZip(out)) throw problem("This zip holds another zip (" + entry.name + "). Open that one and choose its files.", true);
          files.push(Object.assign({ bytes: out }, where));
        }, function (e) {
          if (!(e instanceof Problem) || e.whole) throw e;
          files.push(Object.assign({ failed: e.message }, where));
        });
      });
    }, Promise.resolve()).then(function () { return files; });
  }

  function systemFile(path) { // what macOS and Windows add to a zip on their own: never the person's data
    var parts = String(path).split("/"), last = parts[parts.length - 1];
    return parts.indexOf("__MACOSX") >= 0 || /^\._/.test(last) || /^(\.ds_store|thumbs\.db|desktop\.ini)$/i.test(last);
  }
  function readme(name) { return /^readme/i.test(name); } // an export's own words about itself: passed over quietly
  function readable(name) { return /\.(csv|tsv|txt|json)$/i.test(name) && !readme(name); }

  function tablesOf(name, bytes, budget) {
    var read = decode(bytes, name), text = read.text, table;
    if (/\.json$/i.test(name) || (/^\s*[\[{]/.test(text) && !/\.(csv|tsv|txt)$/i.test(name))) table = readJson(text, name, budget);
    else table = parseDelimited(text, name, budget);
    table.encoding = read.encoding;
    return [table];
  }

  // What a file holds: {tables, notImported: [{name, why}], passed: [names]}. Inside a zip, a file the page cannot
  // read is listed as not imported with its reason, and the others are read: only a bound of the whole zip stops it.
  // Each table keeps where it was in the zip (path, folder, short: its own name): a join between files is made only
  // inside one folder. A name two folders share is shown with its folder.
  // alive: false once a newer file is picked, so a slower read never draws over it.
  function readFile(file, alive) {
    if (file.size > LIMITS.fileBytes) return Promise.reject(problem(file.name + " is " + megabytes(file.size) + ". The page reads files up to " + megabytes(LIMITS.fileBytes) + ": export a shorter period."));
    var budget = { cells: 0, expanded: 0 };
    return file.arrayBuffer().then(function (buffer) {
      if (!alive()) throw problem("", true);
      var bytes = new Uint8Array(buffer);
      if (!isZip(bytes)) {
        var alone = tablesOf(file.name, bytes, budget);
        alone.forEach(function (t) { t.short = t.name; t.path = t.name; t.folder = ""; });
        return { tables: alone, notImported: [], passed: [], zip: false };
      }
      return readZip(bytes, budget, alive).then(function (files) {
        var tables = [], notImported = [], manifestFailed = null;
        files.forEach(function (f) {
          var made = null, why = f.failed || null;
          if (!why) {
            try { made = tablesOf(f.name, f.bytes, budget); } catch (e) {
              if (!(e instanceof Problem) || e.whole) throw e;
              why = e.message;
            }
          }
          if (why) {
            notImported.push({ name: f.name, why: why });
            if (norm(f.name) === "manifest.csv") manifestFailed = why;
            return;
          }
          made.forEach(function (t) { t.short = f.name; t.path = f.path; t.folder = f.folder; });
          tables = tables.concat(made);
        });
        var counts = Object.create(null);
        tables.forEach(function (t) { counts[norm(t.short)] = (counts[norm(t.short)] || 0) + 1; });
        tables.forEach(function (t) { if (counts[norm(t.short)] > 1) t.name = t.path; });
        if (!tables.length) {
          throw problem(notImported.length ? "No file in this zip could be read. " + notImported.map(function (x) { return x.why; }).join(" ")
            : "This zip holds no CSV or JSON file.");
        }
        return { tables: tables, notImported: notImported, passed: files.passed, zip: true, manifestFailed: manifestFailed };
      });
    });
  }

  // ------------------------------------------------------------ known shapes

  var BODY = ["weight", "waist", "hips", "chest", "arm", "thigh", "steps", "sleep_hours", "resting_hr", "water_ml"];
  var LENGTHS = ["waist", "hips", "chest", "arm", "thigh"];
  var FIELDS = {
    // Notes is not a choice of a weigh-in's or a food's column but in Spotter's own files (spotterNoted): any other
    // file's comment column starts on Leave out, and is kept as a note only when the person picks it.
    body: ["weight", "weight_lb"].concat(BODY.slice(1), ["metric", "amount", "unit", "keep_note"]),
    lift: ["exercise", "weight", "weight_lb", "reps", "sets", "workout", "set_type", "warmup", "distance", "distance_m", "seconds", "minutes", "clock", "unit", "notes", "keep_note"],
    // What log keeps of a food (imports.BOUND_FOOD_FIELDS), each sent as the file writes it; a portion's unit is
    // written after its amount, as one portion.
    food: ["description", "kcal", "meal", "protein_g", "carbs_g", "fat_g", "portion", "portion_unit", "keep_note"],
    // Every field import_entries takes for a cardio row (imports.ROW_FIELDS), speed in the call's distance unit.
    cardio: ["exercise", "minutes", "seconds", "clock", "distance", "incline_pct", "speed", "avg_hr", "machine_kcal", "unit", "notes", "keep_note"]
  };
  var FIELD_WORDS = {
    skip: "Leave out", date: "Date", time: "Time of day, read with the date", source_id: "Its id in the app", deleted: "Deleted mark",
    weight: "Weight", weight_lb: "Pounds beside stones (the 4 in 12 st 4 lb)", waist: "Waist", hips: "Hips", chest: "Chest", arm: "Arm", thigh: "Thigh", steps: "Steps",
    sleep_hours: "Sleep hours", resting_hr: "Resting heart rate", water_ml: "Water (ml)",
    metric: "What is measured (a name per row)", amount: "Amount (with the name)", unit: "Unit (per row)",
    exercise: "Exercise", reps: "Reps", sets: "Sets: each row is that many sets", workout: "Workout (sets with the same go together)",
    set_type: "Set type (warm-ups)", warmup: "Warm-up mark, true or yes",
    distance: "Distance", distance_m: "Distance in metres", seconds: "Time in seconds", minutes: "Time in minutes",
    clock: "Time written as 0:28:15 or 1h 12m", notes: "Notes", keep_note: "Keep as a note on the entry",
    description: "Food description", kcal: "Calories (kcal)", meal: "Meal", avg_hr: "Average heart rate",
    incline_pct: "Incline, in %", speed: "Speed, the distance an hour", machine_kcal: "Calories the machine showed",
    estimated_kcal: "Spotter's calorie estimate", estimate_weight_kg: "The body weight Spotter's estimate used, in kg",
    protein_g: "Protein, in grams", carbs_g: "Carbs, in grams", fat_g: "Fat, in grams",
    portion: "Portion eaten, as written", portion_unit: "Portion's unit, written after the portion",
    source: "Who gave the calories, as Spotter writes it", estimated: "Spotter's mark: calories estimated", macros_estimated: "Spotter's mark: macros estimated",
    servings: "Servings of a saved food", grams: "Grams of a USDA food", usda_fdc_id: "USDA food id",
    session: "Its session: dated from lift_sessions.csv, and sent as the session's id in the app"
  };
  // A Spotter export's own words on a food entry: who gave its number, its marks of an estimate, and a saved or USDA food's
  // amount and id, sent as written only for a Spotter file (imports._food_kept). The saved food's own id is not sent:
  // saved foods are not imported, so it would name nothing in this account.
  var SPOTTER_FOOD = ["source", "estimated", "macros_estimated", "servings", "grams", "usda_fdc_id"];
  function spotterFood(entry) { return !!(entry.shape && entry.shape.source === "spotter" && entry.kind === "food"); }
  // A Spotter export's own notes column on a weigh-in or a food, sent as it stands. The other kinds take one of any file.
  function spotterNoted(entry) {
    return !!(entry.shape && entry.shape.source === "spotter" && entry.kind === entry.shape.kind && entry.shape.fields.notes) &&
      FIELDS[entry.kind].indexOf("notes") < 0;
  }
  // A Spotter export's own cardio estimate: sent, as written, only for a Spotter file and only with both columns, so
  // the entry keeps it (imports._kept_estimate). Any other file's cardio is estimated by Spotter from body weight now.
  var SPOTTER_ESTIMATE = ["estimated_kcal", "estimate_weight_kg"];
  function spotterCardio(entry) { return !!(entry.shape && entry.shape.source === "spotter" && entry.kind === "cardio"); }
  var KIND_WORDS = { body: "Weigh-ins and body sizes", lift: "Lift sets", food: "Food", cardio: "Cardio", none: "Leave this file out" };
  var FORMATS = {
    iso: "2026-04-29 or 2026/04/29, with or without a time", dmy_text: "29 Apr 2026, 20:50", mdy_text: "Apr 29, 2026, 8:50:00 PM",
    dmy: "29/04/2026 or 29.04.2026", mdy: "04/29/2026", dmy2: "29/04/26, the year read as 2026", mdy2: "04/29/26, the year read as 2026"
  };
  // The languages the page reads month names and column names in. One table: a language, a month's name or a column's
  // word is added here and nowhere else. A month reads by its name or any start of it of 3 letters or more that only one
  // month has (dez, sept, juil; jui could be June or July and does not read), accents or none; short: the forms that are
  // no start of a name. columns: the words for what Spotter keeps, each as the English word it means.
  var LANGUAGES = {
    English: { months: "january february march april may june july august september october november december", short: {}, columns: {} },
    German: { months: "januar februar märz april mai juni juli august september oktober november dezember", short: { mrz: 3, maerz: 3, "jänner": 1, "jän": 1, feber: 2 },
      columns: { date: ["datum"], time: ["zeit", "uhrzeit"], weight: ["gewicht", "körpergewicht"], exercise: ["übung", "übungen", "übungsname", "aktivität"], sets: ["sätze", "anzahl sätze"],
        reps: ["wiederholungen", "wiederholung", "wdh"], distance: ["distanz", "strecke", "entfernung"], duration: ["dauer"], calories: ["kalorien", "energie"], protein: ["eiweiß", "eiweiss", "proteine"],
        carbohydrates: ["kohlenhydrate"], fat: ["fett", "fette"], notes: ["notiz", "notizen", "bemerkung", "bemerkungen", "kommentar"], steps: ["schritte"], waist: ["bauchumfang"], hips: ["hüfte"],
        chest: ["brust", "brustumfang"], thigh: ["oberschenkel"], meal: ["mahlzeit"], description: ["lebensmittel", "beschreibung"], speed: ["geschwindigkeit"], "heart rate": ["puls", "herzfrequenz"], unit: ["einheit"] } },
    Spanish: { months: "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre", short: { setiembre: 9 },
      columns: { date: ["fecha", "día"], time: ["hora"], weight: ["peso", "peso corporal"], exercise: ["ejercicio", "ejercicios", "actividad"], sets: ["series"], reps: ["repeticiones"], distance: ["distancia"],
        duration: ["duración"], calories: ["calorías", "energía"], protein: ["proteína", "proteínas"], carbohydrates: ["carbohidratos", "hidratos de carbono"], fat: ["grasa", "grasas"], notes: ["nota", "notas", "comentarios"],
        steps: ["pasos"], waist: ["cintura"], hips: ["cadera"], chest: ["pecho"], arm: ["brazo"], thigh: ["muslo"], meal: ["comida"], description: ["alimento", "alimentos", "descripción"], speed: ["velocidad"],
        "heart rate": ["frecuencia cardíaca", "frecuencia cardiaca"], unit: ["unidad"] } },
    French: { months: "janvier février mars avril mai juin juillet août septembre octobre novembre décembre", short: {},
      columns: { date: ["jour"], time: ["heure"], weight: ["poids", "poids de corps", "poids corporel"], exercise: ["exercice", "exercices", "activité"], sets: ["séries"], reps: ["répétitions"], distance: [], duration: ["durée"],
        calories: ["énergie"], protein: ["protéine", "protéines"], carbohydrates: ["glucides"], fat: ["lipides", "graisses"], notes: ["remarque", "remarques", "commentaire", "commentaires"], steps: ["pas"], waist: ["tour de taille"],
        hips: ["hanches"], chest: ["poitrine"], arm: ["bras"], thigh: ["cuisse"], meal: ["repas"], description: ["aliment", "aliments"], speed: ["vitesse"], "heart rate": ["fréquence cardiaque"], unit: ["unité"] } },
    Portuguese: { months: "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro", short: {},
      columns: { date: ["data", "dia"], weight: ["peso"], exercise: ["exercício", "exercícios", "atividade"], sets: ["séries"], reps: ["repetições"], distance: ["distância"], duration: ["duração"], calories: ["calorias", "energia"],
        protein: ["proteína", "proteínas"], carbohydrates: ["carboidratos", "hidratos"], fat: ["gordura", "gorduras"], notes: ["notas", "observações"], steps: ["passos"], hips: ["quadril"], chest: ["peito"], arm: ["braço"], thigh: ["coxa"],
        meal: ["refeição"], speed: ["velocidade"], "heart rate": ["frequência cardíaca"], unit: ["unidade"] } },
    Italian: { months: "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre", short: {},
      columns: { date: ["data", "giorno"], time: ["ora"], weight: ["peso", "peso corporeo"], exercise: ["esercizio", "esercizi", "attività"], reps: ["ripetizioni"], distance: ["distanza"], duration: ["durata"], calories: ["calorie"],
        protein: ["proteina", "proteine"], carbohydrates: ["carboidrati"], fat: ["grassi"], notes: ["commenti"], steps: ["passi"], waist: ["girovita"], hips: ["fianchi"], chest: ["petto"], arm: ["braccio"], thigh: ["coscia"], meal: ["pasto"],
        description: ["alimenti", "descrizione"], speed: ["velocità"], "heart rate": ["frequenza cardiaca"], unit: ["unità"] } },
    Dutch: { months: "januari februari maart april mei juni juli augustus september oktober november december", short: { mrt: 3 },
      columns: { date: ["datum", "dag"], time: ["tijd", "tijdstip"], weight: ["gewicht", "lichaamsgewicht"], exercise: ["oefening", "oefeningen", "activiteit"], sets: ["aantal sets"], reps: ["herhalingen", "herhaling"], distance: ["afstand"],
        duration: ["duur"], calories: ["calorieën"], protein: ["eiwit", "eiwitten"], carbohydrates: ["koolhydraten"], fat: ["vet", "vetten"], notes: ["notitie", "notities", "opmerking", "opmerkingen"], steps: ["stappen"],
        hips: ["heupen", "heup"], chest: ["borst"], thigh: ["dij"], meal: ["maaltijd"], description: ["voedingsmiddel", "beschrijving"], speed: ["snelheid"], "heart rate": ["hartslag"], unit: ["eenheid"] } }
  };
  var MEALS = { breakfast: "breakfast", lunch: "lunch", dinner: "dinner", snack: "snack", snacks: "snack" };
  var STRAVA = { run: "Outdoor Run", ride: "Outdoor Cycling", walk: "Outdoor Walk", hike: "Hiking", swim: "Swimming", elliptical: "Elliptical", "virtual ride": "Stationary Bike" };

  function all(h, names) { return names.every(function (n) { return h.indexOf(n) >= 0; }); }
  function some(h, names) { return names.some(function (n) { return h.indexOf(n) >= 0; }); }

  // Each: id, app, source (namespace), verified (formats read from real files) or "check the columns", the test on
  // the lower-cased headers, the kind, each header's field, the date format and zone, units, options, or a reason the
  // file is left out.
  var SHAPES = [
    { id: "hevy_workouts", app: "Hevy", source: "hevy", verified: true, kind: "lift", format: "dmy_text",
      test: function (h) { return all(h, ["title", "start_time", "exercise_title", "set_index", "set_type", "reps"]) && some(h, ["weight_kg", "weight_lbs"]); },
      fields: { title: "workout", start_time: "start", end_time: "end", description: "notes", exercise_title: "exercise", set_type: "set_type", weight_kg: "weight", weight_lbs: "weight", reps: "reps", distance_km: "distance", distance_miles: "distance", duration_seconds: "seconds",
        superset_id: "superset", exercise_notes: "keep_note", rpe: "rpe" }, noted: ["superset_id", "rpe"],
      options: { warmups: true } },
    { id: "hevy_measurements", app: "Hevy", source: "hevy", verified: true, kind: "body", format: "dmy_text",
      test: function (h) { return h[0] === "date" && some(h, ["weight_kg", "weight_lbs"]) && h.indexOf("fat_percent") >= 0; },
      fields: { date: "date", weight_kg: "weight", weight_lbs: "weight", waist_cm: "waist", waist_in: "waist", hips_cm: "hips", hips_in: "hips", chest_cm: "chest", chest_in: "chest", left_bicep_cm: "arm", left_bicep_in: "arm", left_thigh_cm: "thigh", left_thigh_in: "thigh" } },
    { id: "mfp_nutrition", app: "MyFitnessPal", source: "myfitnesspal", verified: true, kind: "food", format: "iso",
      test: function (h) { return all(h, ["date", "meal", "calories", "fat (g)", "protein (g)"]); },
      fields: { date: "date", meal: "meal", calories: "kcal", "protein (g)": "protein_g", "carbohydrates (g)": "carbs_g", "fat (g)": "fat_g" } },
    { id: "mfp_exercise", app: "MyFitnessPal", source: "myfitnesspal", verified: true, kind: "cardio", format: "iso",
      test: function (h) { return all(h, ["date", "exercise", "type", "exercise calories", "exercise minutes"]); },
      fields: { date: "date", exercise: "exercise", "exercise minutes": "minutes" }, options: { adjustment: true } },
    { id: "mfp_measurement", app: "MyFitnessPal", source: "myfitnesspal", verified: true, kind: "body", format: "iso",
      test: function (h) { return h.length === 2 && h[0] === "date" && h[1] === "weight"; },
      // Date and Weight alone are no signature of MyFitnessPal's: the label holds only beside a file of its own
      // signature in the same pick (weak, shapesFound).
      fields: { date: "date", weight: "weight" }, weak: true, ask: "MyFitnessPal's weight file names no unit: choose it below." },
    { id: "cronometer_daily", app: "Cronometer", source: "cronometer", verified: true, kind: "food", format: "iso",
      test: function (h) { return all(h, ["date", "group", "energy (kcal)", "protein (g)"]); },
      fields: { date: "date", group: "meal", "energy (kcal)": "kcal", "protein (g)": "protein_g", "carbs (g)": "carbs_g", "fat (g)": "fat_g" }, options: { totals: true } },
    { id: "cronometer_servings", app: "Cronometer", source: "cronometer", verified: true, kind: "none",
      test: function (h) { return all(h, ["day", "group", "food name", "amount"]); },
      reason: "Cronometer's servings file: energy and macros come from its daily summary (dailysummary.csv)" },
    { id: "cronometer_biometrics", app: "Cronometer", source: "cronometer", verified: true, kind: "body", format: "iso",
      test: function (h) { return all(h, ["day", "metric", "unit", "amount"]); },
      fields: { day: "date", metric: "metric", unit: "unit", amount: "amount" } },
    { id: "cronometer_exercises", app: "Cronometer", source: "cronometer", verified: true, kind: "cardio", format: "iso",
      test: function (h) { return all(h, ["day", "exercise", "minutes", "calories burned"]); },
      fields: { day: "date", exercise: "exercise", minutes: "minutes" } },
    { id: "cronometer_other", app: "Cronometer", source: "cronometer", verified: true, kind: "none",
      test: function (h) { return all(h, ["day", "group", "note"]) || all(h, ["name", "start", "end", "recurrence"]); },
      reason: "Cronometer's notes and fasts" },
    // The files a Spotter export adds beside its entries once a store is switched (export.py: TIMED, the revisions,
    // the measurement events, the plan changes, the memory's files): what Spotter keeps of each entry, made anew
    // when an entry is written. Before the entry shapes: the measurement events carry date, kind, value and unit too.
    // own_exercises.csv (Stage 9): the person's own exercises and their own names, each offered in the names step.
    { id: "spotter_own", app: "Spotter", source: "spotter", verified: true, kind: "none", own: true,
      test: function (h) { return all(h, ["row", "name", "kind", "records", "linked_to", "hidden", "alias_for"]); },
      reason: "Your own exercises and your own names for exercises", unread: "Not imported: the muscles of your own exercises" },
    // Stage 9, P5: manifest.csv, the archive's format version and its files (read for the version, never imported),
    // and import_batches.csv, the record of earlier imports: shown, never replayed.
    { id: "spotter_manifest", app: "Spotter", source: "spotter", verified: true, kind: "none", manifest: true,
      test: function (h) { return all(h, ["format_version", "file", "rows"]); },
      reason: "The export's list of its files", said: "Read for the export's format version: nothing in it is imported" },
    // weight_metadata.csv: each weigh-in's number and unit as it was logged. Used, and said so: a weigh-in logged as
    // 176.4 lb goes back as 176.4 lb in place of bodyweight.csv's kg, unless the person turns that off (logged).
    { id: "spotter_weights", app: "Spotter", source: "spotter", verified: true, kind: "none", weights: true,
      test: function (h) { return all(h, ["id", "original_value", "original_unit", "occurred_at"]) && h.indexOf("kind") < 0; },
      reason: "Each weigh-in's number and unit as it was logged",
      said: "Used with bodyweight.csv: each weigh-in goes back with the number and unit it was logged with, such as 176.4 lb, in place of that file's kg",
      unused: "Not used: bodyweight.csv's kg are sent for each weigh-in" },
    { id: "spotter_batches", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["row", "batch_id", "state", "kind", "entry_id", "outcome"]); },
      reason: "A record of earlier imports, not imported", said: "Not imported: a record of earlier imports" },
    // import_unwritten.csv (P6): the parts of an import being written that were not written yet when the export was
    // made. Shown, never sent: the import they belong to writes them itself, or keeps the person's day.
    { id: "spotter_unwritten", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["batch_id", "part", "state", "kind", "date", "values"]); },
      reason: "The parts of an import not written yet, not imported",
      said: "Not imported: the parts of an import Spotter had not written yet" },
    // import_mappings.csv (Stage 9): the column choices the person saved on this page. Shown, never read back: this
    // account keeps its own.
    { id: "spotter_mappings", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["fingerprint", "shape", "mapping", "created_at", "used_at"]); },
      reason: "Column choices saved on the import page, not imported",
      said: "Not imported: the column choices saved on the import page" },
    // day_facts.csv and target_changes.csv (migration 0036): what the person said of a day, what happened and the numbers
    // of their own, and the targets they had.
    { id: "spotter_days", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["id", "kind", "about", "date", "state", "revision"]); },
      reason: "What you said of a day, what happened and numbers of your own, not imported",
      said: "Not imported: what you said of a day, such as a rest day or a missed workout. Nor is what happened, such as an illness or a race, nor numbers of your own, such as energy or a grip test" },
    // things.csv, taken.csv and amounts.csv (migration 0044): what the person takes, each time, and what holds how much of it.
    { id: "spotter_things", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) {
        return all(h, ["name", "other_names", "unit", "followed", "joined_to"]) || all(h, ["date", "thing", "count", "note"]) ||
          all(h, ["date", "of", "thing", "value", "source", "said_value"]);
      },
      reason: "What you take or do, and what it and your food hold, not imported",
      said: "Not imported: what you take or do, and what it and your food hold" },
    { id: "spotter_targets", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["id", "target", "value", "from_date"]); },
      reason: "The daily targets you had, not imported", said: "Not imported: the daily targets you had, with their dates" },
    // your_answers.csv (migration 0039): what the person said they want of Spotter. This account keeps its own.
    { id: "spotter_answers", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["question", "answer", "date"]); },
      reason: "What you said you want of Spotter, not imported",
      said: "Not imported: your answers to Spotter's questions on what you want" },
    // own_look.csv (migration 0045): the looks the person's assistant made, 1 a row. This account keeps its own.
    { id: "spotter_look", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return h.length === 2 && all(h, ["which", "look"]); },
      reason: "The look your assistant made for you, not imported", said: "Not imported: the look your assistant made for you" },
    // measurement_events.csv with its notes column: each measurement as logged. measurements.csv has one row a day and no
    // note, so a day's notes are read here and go back on its one entry (dayNotes, in build). An older export's file
    // has no such column, and is spotter_kept's.
    { id: "spotter_events", app: "Spotter", source: "spotter", verified: true, kind: "none", events: true, beside: "spotter_measurements",
      test: function (h) { return all(h, ["id", "date", "kind", "mode", "value", "unit", "original_value", "notes"]); },
      reason: "Each measurement as it was logged: its notes go back only with measurements.csv of the same folder",
      said: "Used with measurements.csv: the notes of a day go back with it" },
    // lift_session_metadata.csv and cardio_metadata.csv: when each workout and cardio entry began, by the entry's id, and
    // what was said of the whole of a workout. Their columns are other files' too, so they are told by their names.
    { id: "spotter_lift_times", app: "Spotter", source: "spotter", verified: true, kind: "none", times: "lift", beside: "spotter_lift_sets",
      test: function (h, name) { return name === "lift_session_metadata.csv" && all(h, ["id", "occurred_at", "original_time", "zone"]); },
      fields: { effort: "effort", minutes: "workout_min", gear: "gear" },
      reason: "When each workout began, how long and how hard it was: used only with lift_sets.csv of the same folder",
      said: "Used with lift_sets.csv: when each workout began, how long and how hard it was" },
    { id: "spotter_cardio_times", app: "Spotter", source: "spotter", verified: true, kind: "none", times: "cardio", beside: "spotter_cardio",
      test: function (h, name) { return name === "cardio_metadata.csv" && all(h, ["id", "occurred_at", "original_time", "zone"]); },
      reason: "When each cardio entry began: used only with cardio_entries.csv of the same folder",
      said: "Used with cardio_entries.csv: when each entry began" },
    // What an import does not bring back, each in the words a person knows it by, before the records of entries below,
    // whose columns some of these have too: those are told by their names.
    { id: "spotter_climbs", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["id", "on_date", "scale", "grade", "attempts", "completed"]); },
      reason: "Your climbs, not imported", said: "Not imported: your climbs, with their names and styles where you gave any" },
    { id: "spotter_climb_times", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h, name) { return name === "climb_metadata.csv" && all(h, ["id", "occurred_at", "revision"]); },
      reason: "When you logged each climb and its note, not imported", said: "Not imported: when you logged each climb, and its note" },
    { id: "spotter_goals", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h, name) { return all(h, ["kind", "start_value", "target_value", "direction"]) || name === "goal_metadata.csv" || all(h, ["kind", "entry_id", "on_date", "field", "old", "new"]); },
      reason: "Your goals and the changes of your plan, not imported", said: "Not imported: your goals, and the changes you made to them and to your program" },
    { id: "spotter_plans", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h, name) {
        return all(h, ["name", "serving_label", "kcal_per_serving"]) || all(h, ["name", "lifts", "saved_on"]) || all(h, ["name", "start_on", "blocks"]) ||
          ["saved_food_metadata.csv", "routine_metadata.csv", "program_metadata.csv"].indexOf(name) >= 0;
      },
      reason: "Your saved foods, routines and program, not imported", said: "Not imported: your saved foods, your routines and your program" },
    { id: "spotter_notes", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["id", "revision", "kind", "scope", "text", "source_domain"]) || all(h, ["retain", "share"]); },
      reason: "Your private notes, not imported", said: "Not imported: your private notes, and whether Spotter keeps them" },
    { id: "spotter_versions", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["kind", "entry_id", "why", "before"]) || all(h, ["entry_id", "revision", "at", "actor", "action", "snapshot"]); },
      reason: "What an entry held before you changed it, not imported", said: "Not imported: what an entry held before you changed it" },
    { id: "spotter_kept", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) {
        return (h.length === 2 && h[0] === "id" && h[1] === "revision") || all(h, ["id", "occurred_at", "original_time", "zone", "revision"]) ||
          all(h, ["id", "date", "kind", "mode", "value", "unit", "original_value"]) ||
          all(h, ["record_id", "operation", "revision"]);
      },
      reason: "Spotter's own record beside each entry: each entry an import writes gets one of its own, with its date and no time" },
    { id: "spotter_bodyweight", app: "Spotter", source: "spotter", verified: true, kind: "body", format: "iso", units: { weight_unit: "kg" },
      test: function (h) { return all(h, ["id", "date", "kg", "logged_by", "deleted_at"]); },
      fields: { id: "source_id", date: "date", kg: "weight", deleted_at: "deleted", notes: "notes" }, prefix: "bodyweight" },
    { id: "spotter_measurements", app: "Spotter", source: "spotter", verified: true, kind: "body", format: "iso", units: { length_unit: "cm" },
      test: function (h) { return all(h, ["id", "date", "kind", "value", "unit", "deleted_at"]); },
      fields: { id: "source_id", date: "date", kind: "metric", value: "amount", unit: "unit", deleted_at: "deleted" }, prefix: "measurement" },
    { id: "spotter_lift_sessions", app: "Spotter", source: "spotter", verified: true, kind: "none", sessions: true,
      test: function (h) { return all(h, ["id", "date", "notes", "logged_by", "deleted_at"]) && h.indexOf("kg") < 0 && h.indexOf("meal") < 0 && h.indexOf("exercise") < 0; },
      fields: { effort: "effort", minutes: "workout_min", gear: "gear" }, // the details of a whole workout, read with its sets
      reason: "Spotter's sessions file: its dates and notes go with the sets in lift_sets.csv",
      said: "Used with lift_sets.csv: each session's date and notes go with its sets, in the same folder" },
    // lift_sets.csv: its session_id is shown as used (the session field), never as left out: it finds each set's date
    // and notes in lift_sessions.csv of its own folder, and is sent as the session's id in the app.
    { id: "spotter_lift_sets", app: "Spotter", source: "spotter", verified: true, kind: "lift", units: { weight_unit: "kg" },
      test: function (h) { return all(h, ["session_id", "exercise", "set_number", "weight_kg", "reps"]); },
      fields: { session_id: "session", exercise: "exercise", weight_kg: "weight", reps: "reps", time_s: "seconds", distance_m: "distance_m",
        reps_left: "reps_left", warm_up: "warmup", same_set: "same_set", side: "side", rest_s: "rest_s", technique: "technique", setup: "setup" }, joined: true },
    { id: "spotter_food", app: "Spotter", source: "spotter", verified: true, kind: "food", format: "iso",
      test: function (h) { return all(h, ["id", "date", "meal", "description", "kcal", "deleted_at"]); },
      fields: { date: "date", meal: "meal", description: "description", kcal: "kcal", deleted_at: "deleted",
        protein_g: "protein_g", carbs_g: "carbs_g", fat_g: "fat_g", portion: "portion", source: "source",
        estimated: "estimated", macros_estimated: "macros_estimated", servings: "servings", grams: "grams", usda_fdc_id: "usda_fdc_id", notes: "notes" } },
    { id: "spotter_cardio", app: "Spotter", source: "spotter", verified: true, kind: "cardio", format: "iso", units: { distance_unit: "km" },
      test: function (h) { return all(h, ["id", "date", "exercise", "minutes", "distance_km", "deleted_at"]); },
      fields: { id: "source_id", date: "date", exercise: "exercise", minutes: "minutes", distance_km: "distance", incline_pct: "incline_pct", speed_kmh: "speed",
        avg_hr_bpm: "avg_hr", machine_kcal: "machine_kcal", notes: "notes", deleted_at: "deleted",
        estimated_kcal: "estimated_kcal", estimate_weight_kg: "estimate_weight_kg",
        effort: "effort", moving_min: "moving_min", climbed_m: "climbed_m", gear: "gear", route: "route", match: "match", result: "result" }, prefix: "cardio_entry" },
    { id: "spotter_other", app: "Spotter", source: "spotter", verified: true, kind: "none",
      test: function (h) { return all(h, ["account_id", "email", "time_zone"]) || all(h, ["topic", "text", "doing"]); },
      reason: "Your account, its settings and your feedback, not imported",
      said: "Not imported: your account and its settings, and the feedback you sent" },
    { id: "strava_activities", app: "Strava", source: "strava", verified: false, kind: "cardio", format: "mdy_text", zone: "utc",
      test: function (h) { return all(h, ["activity id", "activity date", "activity type", "elapsed time", "distance"]); },
      fields: { "activity id": "source_id", "activity date": "start", "activity type": "exercise", "elapsed time": "seconds", distance: "distance", "average heart rate": "avg_hr",
        "activity gear": "gear", "moving time": "moving_s", "elevation gain": "climbed_m" } }
  ];

  var besideOf = Object.create(null); // each shape that a file of times goes with: the kind of its entries
  SHAPES.forEach(function (s) { if (s.times) besideOf[s.beside] = s.times; });
  // The newest Spotter export format this page reads (export.FORMAT_VERSION). The pilot's export, with no
  // manifest.csv, is 1. A newer one is refused before anything is mapped: its files may mean something else now.
  var EXPORT_FORMAT = 2;
  var MANIFEST = SHAPES.filter(function (s) { return s.manifest; })[0];
  // A file the export's manifest.csv names and no row of SHAPES knows: Spotter wrote it, so the person is never asked
  // what its columns are, whatever file a later export adds.
  var LISTED = { id: "spotter_listed", app: "Spotter", source: "spotter", verified: true, kind: "none",
    reason: "Another file of the export, not imported", said: "Not imported: another file of the export" };
  // Each table's shape, read once. In a Spotter archive (a file of it is recognised as Spotter's, or its manifest.csv
  // names a format_version), manifest.csv is the manifest by its name, whatever its columns: a newer format may
  // rename them, and its version must still be read before anything else is.
  function shapesFound(found) {
    found.tables.forEach(function (t) { t.shape = t.headerless ? null : shapeOf(t); });
    // A shape whose columns any app could write (weak) names its app only beside a file of that app's own signature.
    found.tables.forEach(function (t) {
      if (t.shape && t.shape.weak && !found.tables.some(function (o) { return o.shape && !o.shape.weak && o.shape.source === t.shape.source; })) t.shape = null;
    });
    var manifests = found.tables.filter(function (t) { return found.zip && norm(t.short) === "manifest.csv" && t.format === "csv" && !t.headerless; });
    found.spotter = found.tables.some(function (t) { return t.shape && t.shape.source === "spotter"; }) ||
      manifests.some(function (t) { return t.headers.map(norm).indexOf("format_version") >= 0; });
    if (!found.spotter) return;
    manifests.forEach(function (t) { t.shape = MANIFEST; });
    manifests.forEach(function (m) {
      var col = m.headers.map(norm).indexOf("file");
      var named = col < 0 ? [] : m.rows.map(function (r) { return norm(String(r[col] == null ? "" : r[col])); });
      found.tables.forEach(function (t) {
        if (!t.shape && !t.headerless && (t.folder || "") === (m.folder || "") && named.indexOf(norm(t.short)) >= 0) t.shape = LISTED;
      });
    });
  }
  function formatProblem(found) {
    // A manifest.csv that is there but cannot be read hides the export's format: the archive is not opened at all.
    if (found.spotter && found.manifestFailed) {
      return "This Spotter export's manifest.csv cannot be read: " + found.manifestFailed + " Its format cannot be told, so nothing was read or sent. Export it again from Spotter's Settings.";
    }
    var newest = 0, unread = false;
    found.tables.forEach(function (table) {
      if (!table.shape || !table.shape.manifest) return;
      var col = table.headers.map(norm).indexOf("format_version");
      if (col < 0 || !table.rows.length) unread = true;
      table.rows.forEach(function (r) {
        var v = col < 0 ? "" : String(r[col] == null ? "" : r[col]).trim();
        if (!/^[0-9]{1,6}$/.test(v)) unread = true;
        else newest = Math.max(newest, parseInt(v, 10));
      });
    });
    found.formatVersion = newest; // 0: no manifest, the pilot's export (format 1)
    if (newest > EXPORT_FORMAT) return "This Spotter export is in format " + newest + ", newer than this page reads (format " + EXPORT_FORMAT + " and older). Nothing was read or sent. Reload this page and try again: a page from before an update reads only the formats it knew.";
    if (unread) return "This Spotter export's manifest.csv does not say which format it is in. Export it again from Spotter's Settings.";
    return null;
  }

  // A Spotter export writes ' before a text that starts with = + - or @ (export._cell), so a spreadsheet never runs
  // it as a formula, and from format 2 before a text that starts with ' too. Read back, exactly one apostrophe comes
  // off a text that starts with one, so =x, '=x and 'x each come back as written. The pilot's export (no manifest)
  // wrote a text that starts with ' as it is: there one comes off only before = + - or @. Only a Spotter archive's
  // CSV files carry it.
  function unescapeSpotter(found) {
    if (!found.spotter) return;
    var exact = (found.formatVersion || 0) >= 2;
    found.tables.forEach(function (t) {
      if (t.format !== "csv" || !t.shape || t.shape.source !== "spotter") return;
      t.rows.forEach(function (r) {
        for (var k = 0; k < r.length; k++) if (exact ? /^'/.test(r[k]) : /^'[=+\-@]/.test(r[k])) r[k] = r[k].slice(1);
      });
    });
  }

  function shapeOf(table) {
    var h = table.headers.map(norm);
    for (var k = 0; k < SHAPES.length; k++) if (SHAPES[k].test(h, norm(table.short))) return SHAPES[k];
    return null;
  }

  // A unit belongs to its column (rule 2). Each mapped column that holds a number in a unit the person may choose is a
  // slot of a group: weights, distances, speeds and body sizes, each chosen apart. A speed is sent in the send's
  // distance unit, an hour; a distance in metres is sent in km.
  function unitField(field) { // the unit a send names for a field's numbers
    if (field === "weight") return "weight_unit";
    if (field === "distance" || field === "speed") return "distance_unit";
    if (LENGTHS.indexOf(field) >= 0) return "length_unit";
    return null;
  }
  function groupOf(field) { // the choice a field's column takes its unit from
    return field === "speed" ? "speed" : unitField(field);
  }
  // The units each choice offers: those Spotter is sent (UNIT_CHOICES), then those the page turns into one of them (turned).
  var GROUP_UNITS = { weight_unit: ["kg", "lb", "st", "g"], distance_unit: ["km", "mi", "m", "ft", "yd"], speed: ["km", "mi", "m/s"],
    length_unit: ["cm", "in", "mm", "m", "ft"] };
  var GROUP_WORDS = { weight_unit: "weights", distance_unit: "distances", speed: "speeds", length_unit: "body sizes" };
  var UNIT_TEXT = { km: { speed: "km/h" }, mi: { speed: "mph" }, st: { weight_unit: "stones" } };
  function unitText(group, v) { return (UNIT_TEXT[v] && UNIT_TEXT[v][group]) || v; }
  // The one rule for a unit named beside a number, wherever the file names it: in the column's name, beside the number
  // in its cell, in a unit column of the row, or beside a measure named on the row. A field either has a choice of units
  // (GROUP_UNITS) or is kept in one unit (FIXED). A unit of the same thing measured is turned into it exactly (TURNS:
  // 2.5 litres is 2,500 ml, 90 minutes is 1.5 hours); any other unit leaves the row out with its reason, or the column
  // unread (unitTrouble). A number is never read as its field's own unit against a unit the file names.
  var FIXED = { kcal: "kcal", machine_kcal: "kcal", estimated_kcal: "kcal", seconds: "s", minutes: "min", distance_m: "m",
    protein_g: "g", carbs_g: "g", fat_g: "g", water_ml: "ml", avg_hr: "bpm", resting_hr: "bpm", incline_pct: "pct",
    sleep_hours: "h", steps: "steps", estimate_weight_kg: "kg", weight_lb: "lb" };
  // The fields read in their own unit only: a Spotter export's own column, and the pounds beside stones (joinStones),
  // which are one part of a number and no number of their own.
  var OWN_ONLY = { estimate_weight_kg: true, estimated_kcal: true, weight_lb: true };
  // What the page turns, by what is measured: how many of the first unit each one is. The factors of kg, lb, km, mi, cm
  // and in are those of rules.UNITS. Kilojoules are not here: Spotter does not turn them into calories.
  var TURNS = [
    { kg: 1, g: 0.001, mg: 0.000001, lb: 0.45359237, oz: 0.028349523125 },
    { m: 1, km: 1000, cm: 0.01, mm: 0.001, mi: 1609.344, yd: 0.9144, ft: 0.3048, "in": 0.0254 },
    { "km/h": 1, mph: 1.609344, "m/s": 3.6 },
    { s: 1, min: 60, h: 3600, ms: 0.001 },
    { ml: 1, cl: 10, dl: 100, l: 1000 }
  ];
  function turnsOf(from, to) { return TURNS.filter(function (t) { return own(t, from) !== null && own(t, to) !== null; })[0] || null; }
  function turned(n, from, to) { // the number in another unit of the same thing, to 12 figures: 840 mm is 84 cm
    var t = from === to ? null : turnsOf(from, to);
    return t ? parseFloat((n * t[from] / t[to]).toPrecision(12)) : n;
  }
  // The unit a field (or a choice of units) reads a token as, or null when it takes none: km/h is a speed's km, and an m
  // beside a time is minutes. Null for a unit that is not of what the field measures.
  var SPEEDS = { "km/h": "km", km: "km", mph: "mi", mi: "mi", "m/s": "m/s" };
  function takes(field, token) {
    var group = GROUP_UNITS[field] ? field : groupOf(field), mine = own(FIXED, field);
    if (!token) return null;
    if (group === "speed") return own(SPEEDS, token);
    if (group) return GROUP_UNITS[group].indexOf(token) >= 0 ? token : null;
    if (!mine) return null;
    if (token === "m" && turnsOf("min", mine)) return "min";
    return token === mine || (!OWN_ONLY[field] && turnsOf(token, mine)) ? token : null;
  }
  function measured(field) { return !!(groupOf(field) || own(FIXED, field)); } // whether its numbers have a unit
  var TOKEN_WORDS = { kj: "kilojoules", kcal: "calories (kcal)", mm: "millimetres", st: "stones", "m/s": "metres a second",
    ft: "feet", yd: "yards", mg: "milligrams", g: "grams", l: "litres", ml: "millilitres", s: "seconds", min: "minutes",
    h: "hours", kg: "kilograms", lb: "pounds", km: "kilometres", mi: "miles", m: "metres", cm: "centimetres", "in": "inches",
    "km/h": "km an hour", mph: "miles an hour", bpm: "beats a minute", pct: "percent", cl: "centilitres", dl: "decilitres",
    oz: "ounces", floz: "fluid ounces", cup: "cups", glass: "glasses", pint: "pints", gal: "gallons", day: "days", ms: "milliseconds" };
  function unitOfHeader(header, field) { // the unit a column's name gives its field's choice, or null
    var token = headerParts(header).unit;
    return groupOf(field) ? takes(field, token) : null;
  }
  // Why a column's name says its numbers are not in a unit its field takes: null when it names none, or one the
  // field takes. kind: "ask" (the field has a unit choice: it starts empty and is asked) or "refuse" (no choice: the
  // column is not read as that field).
  function unitTrouble(header, field) {
    var token = headerParts(header).unit;
    if (!token || takes(field, token)) return null;
    var label = String(header).trim(), words = TOKEN_WORDS[token] || token;
    if (groupOf(field)) {
      return { kind: "ask", text: label + " names " + words + ", which Spotter does not take for " + GROUP_WORDS[groupOf(field)] +
        ". Choose its unit below only if its numbers are written in it. Otherwise leave the column out." };
    }
    if (FIXED[field]) {
      return { kind: "refuse", text: label + " is in " + words + ", and " + FIELD_WORDS[field] + " takes " + (TOKEN_WORDS[FIXED[field]] || FIXED[field]) +
        " only" + (token === "kj" ? ": Spotter does not turn kilojoules into calories" : "") + ". Leave it out, or export the file in " +
        (TOKEN_WORDS[FIXED[field]] || FIXED[field]) + "." };
    }
    return null;
  }

  // Stones (st) are sent as written, never converted here: a number in stones in the unit st, and a cell of stones and
  // pounds (12 st 4 lb, 12st 4, 12st4lb) whole, as its text, in the unit st_lb, which Spotter's one reader turns into
  // pounds (imports.read_stones reads every cell this pattern takes).
  var STONES_CELL = /^\d{1,3}\s*st(?:ones?)?\s*(\d{1,2}(?:\.\d+)?)\s*(?:lbs?|pounds?)?$/i;
  var STONES_UNREAD = "A row whose stones and pounds do not read as one weight";

  // ------------------------------------------------------------ column names in other languages
  // The words of LANGUAGES, each read as the English word it means, for the first guess only. A file guessed from any of
  // them is not sent until the person ticks that its columns are right (wordsOk).
  function plainLetters(text) { return String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, ""); }
  var WORD_OF = Object.create(null);
  Object.keys(LANGUAGES).forEach(function (l) {
    var columns = LANGUAGES[l].columns;
    Object.keys(columns).forEach(function (en) { columns[en].forEach(function (w) { WORD_OF[plainLetters(w)] = en; }); });
  });
  function inEnglish(header) { // the column's name with its word in English, its unit kept: Gewicht (kg) is weight (kg); or null
    var parts = headerParts(header), en = WORD_OF[plainLetters(parts.base)];
    return en ? en + (parts.unit ? " (" + parts.unit + ")" : "") : null;
  }

  // ------------------------------------------------------------ a comma or a dot inside a number
  // 1,250 is 1250 with a comma between thousands, or 1.25 with a decimal comma, and 1.250 is 1.25, or 1250 with a dot
  // between thousands. The readings give other numbers, so a column is read one way only, told from all its numbers and
  // its file (rule 1). A number only one reading takes (1,250.5, 1,250,000, 82.5, 82,5, 1.250,5) settles its column. A
  // column of whole numbers (steps, reps, sets), or one that holds numbers of 4 digits or more written plain, takes the
  // mark as a separator between thousands. A file split by semicolons takes a comma as the decimal point. Where nothing
  // settles it, the person is asked once for the file, with a number from it. A column whose numbers settle it both
  // ways is refused with the reason. The number is sent plain (1250, 82.5): the page never converts it.
  var NUMERIC = ["weight", "reps", "sets", "distance", "distance_m", "seconds", "minutes", "speed", "incline_pct", "avg_hr", "machine_kcal",
    "kcal", "protein_g", "carbs_g", "fat_g", "waist", "hips", "chest", "arm", "thigh", "steps", "sleep_hours", "resting_hr", "water_ml",
    "amount", "estimated_kcal", "estimate_weight_kg", "servings", "grams", "weight_lb"];
  var WHOLE = { steps: true, reps: true, sets: true };

  // ------------------------------------------------------------ details: how a set, a workout or a cardio entry went
  // One row a field a column can be given. of: what it is a detail of, for each kind of file (a set, or the whole workout
  // or entry). as: the name it is sent by, where that is not the field's own. unit: what its number is kept in, turned as
  // every other field's is. read(text, rule, at, values): the value sent, "" where the cell says nothing, or null where it
  // does not read: then the cell stays in the entry's note as the file writes it, and the page says so with takes. join: how
  // a workout's rows make its one value, where they need not all say the same. A row here is all a new detail needs.
  // rule: what Spotter takes for it, from the page itself (spotter.lift and .cardio, details: import_file._detail_rules):
  // the ends and the steps of an amount, the words of a choice, how many words a label holds. No end and no word is here,
  // so the page sends what Spotter takes, and what it does not take stays in the note.
  function detailRules(kind) { return (spotter && spotter[kind] && spotter[kind].details) || {}; }
  function ruleOf(kind, level, f) {
    var rules = detailRules(kind)[level] || {};
    return own(rules, f) || own(rules, DETAILS[f].as || f) || {};
  }
  function exact(n) { return parseFloat(n.toPrecision(12)); } // 90 s, not 90.00000000000001, once a unit is turned
  function rounded(n, places) { return Math.round(exact(n * Math.pow(10, places))) / Math.pow(10, places); }
  function amount(n, rule, at) { // details._amount
    if (n === null || rule.high === undefined) return null;
    n = exact(n);
    if (n < rule.low || n > rule.high || (rule.above && n <= rule.low) || (rule.step && exact(n / rule.step) % 1)) return null;
    if (!rule.step && n && !rounded(n, rule.places)) return null; // over none, and too small to keep
    return rule.at_most && !(n <= at[rule.at_most]) ? null : n;
  }
  function plainAmount(text, rule) { return amount(number(text), rule); }
  function minutesFrom(text, per) { var n = timeIn(text, per); return n === null ? null : n / 60; }
  function movingIn(per) { return function (text, rule, at) { return amount(minutesFrom(text, per), rule, at); }; }
  function wordKey(text) { return String(text).replace(/[_\-()\[\]{}]/g, " ").toLowerCase().split(/\s+/).filter(Boolean).join(" "); } // shapes.key
  function choice(text, rule) { return own(rule.words || {}, wordKey(text)); }
  // When two labels are one (details.label_key): the key of a name, where a point or a comma between two digits counts, so
  // seat 4.5 is not seat 45, and 4,5 is 4.5. A word of marks alone is its own key.
  function labelKey(word) { return nameKey(String(word).replace(/(\d)[.,](?=\d)/g, "$1\u0001")) || keptName(word); }
  // The person's own words, several with ; between them. Two spellings of one word are one, as it was said last.
  function together(lists) {
    var held = new Map();
    lists.forEach(function (list) { list.forEach(function (w) { held.set(labelKey(w), w); }); });
    return held.size <= (detailRules("lift").words || detailRules("cardio").words || 0) ? Array.from(held.values()) : null;
  }
  // The words of a cell, parted by ;. One in quotes may hold a ; and a quote written twice, as Spotter's export writes it.
  function wordsIn(text) {
    var out = [], rest = String(text), m;
    for (;;) {
      m = /^\s*"((?:[^"]|"")*)"\s*(?:;|$)/.exec(rest);
      if (m) out.push(m[1].replace(/""/g, '"'));
      else { m = /^([^;]*)(?:;|$)/.exec(rest); out.push(m[1]); }
      if (m[0].length === rest.length) return out;
      rest = rest.slice(m[0].length);
    }
  }
  // Whether a word can be kept (rules.required_text): something of it can be seen, no control character, not too long.
  var BLANK_LETTERS = /[\u115f\u1160\u3164\uffa0\u2800]/gu;
  function keepsWord(w, rule) {
    return codepoints(w).length <= rule.letters && !/[\p{Cc}\p{Cs}]/u.test(w) && /[^\s\p{Cf}\p{Mn}\p{Me}]/u.test(w.replace(BLANK_LETTERS, ""));
  }
  function labels(text, rule) {
    var words = wordsIn(text).map(keptName).filter(Boolean);
    if (!words.length || !words.every(function (w) { return keepsWord(w, rule); })) return null;
    if (rule.words) words = words.map(function (w) { return choice(w, rule); }); // of a closed list
    return words.every(Boolean) ? together([words]) : null;
  }
  function earliest(starts) { return starts.reduce(function (a, b) { return Date.parse(b) < Date.parse(a) ? b : a; }); }
  function agreed(values) { return values.every(function (v) { return same(v, values[0]); }) ? values[0] : null; }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  // What a field takes, for the words of a cell that does not read
  function spanOf(noun) {
    return function (rule) {
      return (rule.above ? "more than " + rule.low.toLocaleString("en-GB") + " and at most " : rule.low.toLocaleString("en-GB") + " to ") +
        rule.high.toLocaleString("en-GB") + (noun ? " " + noun : "") + (rule.step === 0.5 ? ", in halves" : rule.step === 1 ? ", a whole number" : "");
    };
  }
  function listed(rule) { var s = rule.shown; return s.slice(0, -1).join(", ") + " or " + s[s.length - 1]; }
  function ownWords(rule) {
    return detailRules("lift").words + " words of your own at most, with ; between them, each of " + rule.letters + " characters at most";
  }
  var SET = { lift: "set" }, WORKOUT = { lift: "whole" }, ENTRY = { cardio: "whole" }, EITHER = { lift: "whole", cardio: "whole" };
  var MOVING = function (rule) { return spanOf("minutes")(rule) + ", no longer than the entry's own"; };
  var YES_NO = { "true": true, yes: true, y: true, "1": true, "false": false, no: false, n: false, "0": false };
  var DETAILS = {
    reps_left: { of: SET, words: "Reps left in the set, 0 to 10", takes: spanOf(), number: true, read: plainAmount },
    // the scale counts reps left from its least up: 10 is none left, 9 is 1. Under that it gives a span, never a count
    rpe: { of: SET, as: "reps_left", words: "RPE of the set, kept as reps left", takes: spanOf(), number: true,
      read: function (text, rule) { var n = plainAmount(text, rule); return n === null ? null : exact(rule.zero + rule.by * n); } },
    warmup: { of: SET, as: "warm_up", takes: function () { return "true or false, or yes or no"; }, read: function (text) { return own(YES_NO, norm(text)); } },
    // a drop or a rest-pause: the set before it going on. The first set of a lift is never one (lifts.begun)
    same_set: { of: SET, words: "Part of the set before it, such as a drop, true or yes", takes: function () { return "true or false, or yes or no"; },
      read: function (text) { return own(YES_NO, norm(text)); } },
    side: { of: SET, words: "Side, left or right", takes: listed, read: choice },
    rest_s: { of: SET, words: "Rest before the set, in seconds", takes: spanOf("seconds"), unit: "s", read: function (text, rule) { return amount(timeIn(text, 1), rule); } },
    technique: { of: SET, words: "How the set was done, such as paused", takes: ownWords, read: labels, join: together },
    superset: { of: SET, as: "technique", words: "Superset, by its number", takes: ownWords, read: function (text, rule) { return labels("superset " + text, rule); }, join: together },
    setup: { of: SET, words: "Set-up, such as seat 4 or pin 12", takes: ownWords, read: labels, join: together },
    start: { of: EITHER, words: "When it started, with the date or beside it", takes: function () { return "a time of day, or a date with one, on the entry's own day"; }, join: earliest,
      read: function (text, rule, at) { var began = at.moment(text); return began && began.slice(0, 10) !== at.day && dayOf(began) !== at.day ? null : began; } },
    workout_min: { of: WORKOUT, as: "minutes", words: "Length of the whole workout, in minutes", takes: spanOf("minutes"), unit: "min",
      read: function (text, rule) { return amount(minutesFrom(text, 60), rule); } },
    end: { of: WORKOUT, as: "minutes", words: "When the workout ended, for its length", takes: function (rule) { return "a time " + spanOf("minutes")(rule) + " after the start"; },
      read: function (text, rule, at, values) {
        var ended = at.moment(text);
        return ended ? (values.start ? amount((Date.parse(ended) - Date.parse(values.start.value)) / 60000, rule) : null) : ended;
      } },
    effort: { of: EITHER, words: "How hard all of it was, 0 to 10", takes: spanOf(), number: true, read: plainAmount },
    moving_min: { of: ENTRY, words: "Moving time, in minutes", takes: MOVING, unit: "min", read: movingIn(60) },
    moving_s: { of: ENTRY, as: "moving_min", words: "Moving time, in seconds", takes: MOVING, unit: "s", read: movingIn(1) },
    climbed_m: { of: ENTRY, words: "Height climbed, in metres", takes: spanOf("metres"), unit: "m", read: plainAmount },
    gear: { of: EITHER, words: "Gear, such as shoes or a bike", takes: ownWords, read: labels, join: together },
    route: { of: ENTRY, words: "Route, such as river loop", takes: ownWords, read: labels, join: together },
    match: { of: ENTRY, words: "Match: who or what it was, such as doubles", takes: ownWords, read: labels, join: together },
    result: { of: ENTRY, words: "Result of the match: won, lost or drew", takes: listed, read: labels, join: together }
  };
  // What a set type says, as the fields that say the same, each with its cell. Any other word stays in the note.
  var TYPE_SAYS = { warmup: { warmup: "yes" }, failure: { reps_left: "0" }, dropset: { same_set: "yes", technique: "drop set" },
    restpause: { same_set: "yes", technique: "rest-pause" } };
  function typeSays(text) { return /warm/.test(norm(text)) ? TYPE_SAYS.warmup : own(TYPE_SAYS, norm(text).replace(/[^a-z]/g, "")); }
  // Each row of the table put in the lists every field is in: the choices of its kinds (before the units and the notes),
  // its words, its unit, and the numbers whose comma or dot is read by their column.
  Object.keys(DETAILS).forEach(function (f) {
    var row = DETAILS[f];
    Object.keys(row.of).forEach(function (kind) { if (FIELDS[kind].indexOf(f) < 0) FIELDS[kind].splice(FIELDS[kind].indexOf("unit"), 0, f); });
    if (row.words) FIELD_WORDS[f] = row.words;
    if (row.unit) FIXED[f] = row.unit;
    if (row.unit || row.number) NUMERIC.push(f);
  });
  function isDetail(f) { return own(DETAILS, f) !== null; }
  // The details a file row gives of a set or of the whole (level): {values: {name: {value, label, text}}, kept: [[label,
  // text, why]]}. kept: each cell for the note, one that does not read, or that says a detail otherwise than a field before
  // it in the table did.
  function detailsOf(entry, kind, level, raw, cells, at, said) {
    var out = { values: Object.create(null), kept: [] }, type = level === "set" ? typeSays(cells.set_type) : null;
    Object.keys(DETAILS).forEach(function (f) {
      var row = DETAILS[f], name = row.as || f, given = [];
      if (row.of[kind] !== level) return;
      if (cells[f]) given.push([cells[f], cells.colOf[f]]);
      if (type && own(type, f)) given.push([type[f], cells.colOf.set_type]);
      given.forEach(function (g) {
        var label = labelOf(entry.table, g[1]), text = String(raw[g[1]]).trim(), made = { turned: Object.create(null) }, rule = ruleOf(kind, level, f);
        var value = row.read(row.unit ? inOwnUnit(entry, { units: [] }, f, g[0], g[1], made) : g[0], rule, at, out.values);
        if (value === "") return;
        if (value === null) { out.kept.push([label, text, "It takes " + row.takes(rule) + "."]); return; }
        Object.keys(made.turned).forEach(function (k) { said.turned[k] = (said.turned[k] || 0) + made.turned[k]; });
        if (!out.values[name]) out.values[name] = { value: value, label: label, text: text };
        else if (row.join === together && together([out.values[name].value, value])) out.values[name].value = together([out.values[name].value, value]);
        else if (!same(out.values[name].value, value)) out.kept.push([label, text, "Another column of the row says it otherwise."]);
      });
    });
    return out;
  }
  function putDetails(onto, values) { Object.keys(values).forEach(function (name) { onto[name] = values[name].value; }); }
  function joinOf(name) { return Object.keys(DETAILS).filter(function (f) { return (DETAILS[f].as || f) === name; }).map(function (f) { return DETAILS[f].join; })[0] || agreed; }
  // A workout's own details, from those its rows give. Where its rows do not make one value, none is sent: each stays in
  // the note beside its set.
  function wholeOf(sets) {
    var given = Object.create(null), out = Object.create(null);
    sets.forEach(function (x) { Object.keys(x.whole).forEach(function (name) { (given[name] = given[name] || []).push([x, x.whole[name]]); }); });
    Object.keys(given).forEach(function (name) {
      var value = joinOf(name)(given[name].map(function (g) { return g[1].value; }));
      if (value !== null) out[name] = { value: value };
      else given[name].forEach(function (g) { g[0].keep.push([g[1].label, g[1].text, "The rows of one workout do not agree on it."]); });
    });
    return out;
  }
  // What the page says of the cells kept in a note because no detail could be sent for them: one line a column and reason.
  var NOTED_SAID = 3; // lines named one by one: the server takes 10 lines of how a file was read
  function tellKept(said, kept) {
    kept.forEach(function (k) {
      if (!k[2]) return; // a column the person keeps as a note
      var key = k[0] + "\u0000" + k[2], x = said.noted[key] || (said.noted[key] = { label: k[0], text: k[1], why: k[2], rows: 0 });
      x.rows++;
    });
  }
  function notedWords(said) {
    var all = Object.keys(said.noted).map(function (k) { return said.noted[k]; });
    var out = all.slice(0, NOTED_SAID).map(function (x) {
      var short = function (text, n) { return cleanNote(text).replace(/\s+/g, " ").slice(0, n); };
      return short(x.label, 60) + ": " + count(x.rows, "row keeps", "rows keep") + " it in the note as written, such as " + short(x.text, 40) + ". " + x.why;
    });
    if (all.length > NOTED_SAID) out.push(count(all.length - NOTED_SAID, "other column", "other columns") + " like these: what does not read is in the note as written.");
    return out;
  }
  // The column a file's dates are in: the one given the date, else the one given the start, which can hold both.
  function dateColOf(fields) { var at = fields.indexOf("date"); return at < 0 ? fields.indexOf("start") : at; }
  function numberPart(v) { return /^([-+]?)(\d[\d.,]*)(.*)$/.exec(String(v == null ? "" : v).trim()); }
  function marksOf(token) { // plain, english (1,250.5 or 82.5), euro (82,5 or 1.250,5), comma (1,250), dot (1.250), or bad
    if (!/[.,]/.test(token)) return "plain";
    if (/^\d{1,3}(,\d{3})+\.\d+$/.test(token) || /^\d{1,3}(,\d{3}){2,}$/.test(token)) return "english";
    if (/^\d{1,3}(\.\d{3})+,\d+$/.test(token) || /^\d{1,3}(\.\d{3}){2,}$/.test(token)) return "euro";
    if (/^\d{1,3},\d{3}$/.test(token) && !/^0,/.test(token)) return "comma";
    if (/^\d{1,3}\.\d{3}$/.test(token) && !/^0\./.test(token)) return "dot";
    if (/^\d+,\d+$/.test(token)) return "euro";
    if (/^\d+\.\d+$/.test(token)) return "english";
    return "bad";
  }
  // A column's reading: {how: plain, thousands (commas out), decimal (dots out, the comma a point), ask, mixed}, with
  // the numbers that settle it or the one that is asked about.
  function readingOfColumn(entry, col) {
    var table = entry.table, seen = { plain: null, english: null, euro: null, comma: null, dot: null }, big = false;
    for (var r = 0; r < table.rows.length; r++) { // every row: one far down settles the column too
      var m = numberPart(table.rows[r][col]);
      if (!m) continue;
      var kind = marksOf(m[2]);
      if (kind === "bad") continue;
      if (kind === "dot" && table.delimiter !== ";") kind = "english"; // a dot between thousands: only beside a decimal comma's semicolons
      if (seen[kind] === null) seen[kind] = { text: m[2], row: lineOf(table, r) };
      if (kind === "plain" && m[2].length >= 4) big = true;
    }
    var field = entry.fields[col];
    if (seen.english && seen.euro) return { how: "mixed", a: seen.english.text, b: seen.euro.text };
    if (seen.euro) return { how: "decimal" };
    if (seen.english) return { how: "thousands" };
    if (!seen.comma && !seen.dot) return { how: "plain" };
    if (seen.comma && seen.dot) return { how: "mixed", a: seen.comma.text, b: seen.dot.text };
    var mark = seen.comma ? "comma" : "dot";
    if (WHOLE[field] || big) return { how: mark === "comma" ? "thousands" : "decimal" };
    if (mark === "comma" && table.delimiter === ";") return { how: "decimal" };
    return { how: "ask", mark: mark, example: seen[mark].text, row: seen[mark].row };
  }
  function numberReadings(entry) {
    var out = Object.create(null);
    if (!(entry.kind === "none" || (entry.shape && entry.shape.kind === "none"))) {
      entry.fields.forEach(function (f, col) { if (NUMERIC.indexOf(f) >= 0) out[col] = readingOfColumn(entry, col); });
    }
    entry.readings = out;
  }
  function numberAsk(entry) { // the file's one question: its first column that asks, or null
    var cols = Object.keys(entry.readings || {}).filter(function (c) { return entry.readings[c].how === "ask"; });
    return cols.length ? { col: +cols[0], reading: entry.readings[cols[0]] } : null;
  }
  function howOf(entry, col) { // how a column's numbers are read now: the person's answer for an asked column
    var r = entry.readings && entry.readings[col];
    if (!r) return "plain";
    if (r.how !== "ask") return r.how;
    if (entry.numbers === "thousands") return r.mark === "comma" ? "thousands" : "decimal";
    if (entry.numbers === "decimal") return r.mark === "comma" ? "decimal" : "plain";
    return "ask";
  }
  function numberAs(v, how) { // a cell with its number written plain: 1,250 is 1250, 82,5 is 82.5; the rest as written
    if (how !== "thousands" && how !== "decimal") return v;
    var m = numberPart(v);
    if (!m || marksOf(m[2]) === "bad") return v;
    var token = how === "thousands" ? m[2].replace(/,/g, "") : m[2].replace(/\./g, "").replace(",", ".");
    return m[1] + token + m[3];
  }
  function groupedValue(text) { return text.replace(/[.,]/g, ""); } // 1,250 read with a mark between thousands
  function pointValue(text) { return String(parseFloat(text.replace(",", "."))); } // 1,250 or 1.250 read with a decimal point
  function numberQuestion(entry, asked) {
    var ex = asked.reading.example, mark = asked.reading.mark === "comma" ? "comma" : "dot";
    return labelOf(entry.table, asked.col) + " writes " + ex + " in row " + asked.reading.row + ". That is " + groupedValue(ex) + " if the " + mark +
      " is between thousands, or " + pointValue(ex) + " if it is the decimal point, and nothing else in the file tells which. Say which below: your answer holds for the whole file.";
  }
  function plainCell(entry, row, col) { return numberAs(String(row[col] == null ? "" : row[col]).trim(), howOf(entry, col)); }
  function lineOf(table, r) { return table.lines ? table.lines[r] : r + 1; }

  // Units: the ones a send names (UNIT_CHOICES), and Spotter's own (BASE). Any other unit a choice offers (metres,
  // millimetres, grams) is a file's own only: its numbers are turned into Spotter's own before they are sent (turned).
  // Stones are in no list the page turns: they are sent as written.
  var UNIT_CHOICES = { weight_unit: ["kg", "lb", "st"], distance_unit: ["km", "mi"], length_unit: ["cm", "in"] };
  var BASE = { weight_unit: "kg", distance_unit: "km", length_unit: "cm" };
  function sentUnit(u, unit) { return UNIT_CHOICES[u].indexOf(unit) >= 0 ? unit : BASE[u]; } // what a column's numbers are sent in
  // Every unit word as a file writes it, beside a number, in a column's name or in a unit column, to its token. The one
  // list of them: a word is added here and nowhere else. The last kind holds units of a measure Spotter keeps that it
  // cannot turn exactly (a cup, a pint, a fluid ounce: their sizes differ by country), so they are known and refused.
  var UNIT_WORDS = {
    weight_unit: { kg: "kg", kgs: "kg", kilo: "kg", kilos: "kg", kilogram: "kg", kilograms: "kg", lb: "lb", lbs: "lb", pound: "lb", pounds: "lb",
      st: "st", stone: "st", stones: "st" },
    mass: { g: "g", gr: "g", gram: "g", grams: "g", gramm: "g", gramme: "g", grammes: "g", mg: "mg", milligram: "mg", milligrams: "mg", oz: "oz", ounce: "oz", ounces: "oz" },
    length: { km: "km", kms: "km", kilometer: "km", kilometers: "km", kilometre: "km", kilometres: "km", mi: "mi", mile: "mi", miles: "mi",
      m: "m", meter: "m", meters: "m", metre: "m", metres: "m", cm: "cm", centimeter: "cm", centimeters: "cm", centimetre: "cm", centimetres: "cm",
      mm: "mm", millimeter: "mm", millimeters: "mm", millimetre: "mm", millimetres: "mm", "in": "in", "in.": "in", inch: "in", inches: "in",
      ft: "ft", foot: "ft", feet: "ft", yd: "yd", yds: "yd", yard: "yd", yards: "yd" },
    speed: { "km/h": "km/h", "km/hr": "km/h", kmh: "km/h", kph: "km/h", kmph: "km/h", mph: "mph", "mi/h": "mph", "m/s": "m/s" },
    time: { s: "s", sec: "s", secs: "s", second: "s", seconds: "s", min: "min", mins: "min", minute: "min", minutes: "min",
      h: "h", hr: "h", hrs: "h", hour: "h", hours: "h", ms: "ms", millisecond: "ms", milliseconds: "ms", day: "day", days: "day" },
    volume: { ml: "ml", milliliter: "ml", milliliters: "ml", millilitre: "ml", millilitres: "ml", cl: "cl", dl: "dl", l: "l", liter: "l", liters: "l", litre: "l", litres: "l" },
    others: { kcal: "kcal", cal: "kcal", kj: "kj", kilojoules: "kj", bpm: "bpm", "beats/min": "bpm", "beats per minute": "bpm", "%": "pct", pct: "pct", percent: "pct", steps: "steps" },
    unturned: { "fl oz": "floz", floz: "floz", "fl. oz": "floz", "fluid ounce": "floz", "fluid ounces": "floz", cup: "cup", cups: "cup", glass: "glass", glasses: "glass",
      pint: "pint", pints: "pint", gal: "gal", gallon: "gal", gallons: "gal" }
  };

  // A column's name and the unit it carries: "Duration(s)", "Weight (kg)", "Distance [m]", "weight_kg", "Time in
  // seconds", "Speed (km/h)", "waist_in", "Hips in.". {base: the name without the unit, unit: a token of NAME_UNITS,
  // or null}. A unit is a whole token in a unit's place: in brackets, after an underscore, or last after "in" ("Waist
  // in mm"). Units of one or two letters that are also words (s, h, hr, l) count only in brackets, and "in" is inches
  // only as (in), _in or "in." at the end: never the English word, as in "Waist (measured in morning)".
  var NAME_UNITS = Object.create(null);
  Object.keys(UNIT_WORDS).forEach(function (kind) { Object.keys(UNIT_WORDS[kind]).forEach(function (w) { NAME_UNITS[w] = UNIT_WORDS[kind][w]; }); });
  function tokenOf(word) { var u = norm(word).replace(/\s+/g, " "); return own(NAME_UNITS, u) || own(NAME_UNITS, u.replace(/\.$/, "")); } // a unit word's token, or null
  var LOOSE_UNITS = /^(sec|secs|seconds|min|mins|minutes|hours?|kg|kgs|lb|lbs|st|stones?|km|kms|mi|miles|m|meters|metres|cm|mm|ft|feet|yd|yds|yards|kcal|kj|ml|cl|dl|lit(?:er|re)s?|bpm|pct|percent|g|mg|oz|ounces|cups?|glasses|pints|gallons|kmh|kph|mph)$/;
  function headerParts(header) {
    var h = norm(header).replace(/\s+/g, " "), m;
    if (own(NAME_UNITS, h) && h.length > 1) return { base: h, unit: NAME_UNITS[h] }; // a column named by its unit alone: kg
    m = /^(.*?)[\s_]*[(\[]\s*([^()\[\]]+?)\s*[)\]]$/.exec(h);
    if (m && m[1] && own(NAME_UNITS, m[2])) return { base: m[1].trim(), unit: NAME_UNITS[m[2]] };
    if (m && m[1]) return { base: h, unit: null }; // words in brackets that are no unit: "(measured in morning)"
    m = /^(.*?)[\s_]+in[\s_]+([a-z%\/]+)$/.exec(h); // "time in seconds", "waist in mm"
    if (m && m[1] && own(NAME_UNITS, m[2]) && m[2] !== "in") return { base: m[1].trim(), unit: NAME_UNITS[m[2]] };
    m = /^(.*?)(?:_in|[\s_]in\.)$/.exec(h); // waist_in, Hips in.
    if (m && m[1]) return { base: m[1].trim(), unit: "in" };
    m = /^(.*?)[\s_]+([a-z%\/]+)$/.exec(h);
    if (m && m[1] && LOOSE_UNITS.test(m[2])) return { base: m[1].trim(), unit: NAME_UNITS[m[2]] };
    return { base: h, unit: null };
  }

  // ------------------------------------------------------------ exercise names, read as Spotter reads them
  // The page carries Spotter's matcher for lifts and for cardio (import_file._resolver, from app/rules.py): the key of
  // each name and alias, the plain words with their candidates, and the texts close names are found among. These
  // functions are rules.name_key, rules._places, rules.find_exercise and rules._closest written again, so a name reads
  // here as it reads in chat. tests/browser checks them against the Python on the same names.

  function codepoints(text) { return Array.from(text); }
  function pyKey(text) { return String(text == null ? "" : text).split(/\s+/).filter(Boolean).join(" ").toLowerCase(); }

  function nameKey(text) { // rules.name_key
    var t = String(text).toLowerCase().replace(/'/g, "").replace(/\u2019/g, "").replace(/\./g, "").replace(/&/g, " and ");
    return t.replace(/[-\/]/g, " ").split(/\s+/).filter(Boolean).map(function (w) {
      var n = codepoints(w).length;
      if (n > 4 && /ies$/.test(w)) return w.slice(0, -3) + "y";
      if (n > 4 && /(ch|sh|ss|x|y)es$/.test(w)) return w.slice(0, -2);
      if (n > 2 && /s$/.test(w) && !/ss$/.test(w)) return w.slice(0, -1);
      return w;
    }).join("");
  }

  function places(text) { // rules._places: "Name (Equipment)" with the bracketed word at each place
    var m = /^(.+?)\(([^()]+)\)$/.exec(String(text).trim());
    if (!m || !m[2].trim() || !m[1].trim()) return [text];
    var words = m[1].split(/\s+/).filter(Boolean), inner = m[2].trim(), out = [];
    for (var i = 0; i <= words.length; i++) out.push(words.slice(0, i).concat([inner], words.slice(i)).join(" "));
    return out;
  }

  function own(table, key) { return Object.prototype.hasOwnProperty.call(table, key) ? table[key] : null; }

  function find(name, list) { // rules.find_exercise: {hit} or {word} or {}
    var look = spotter[list], key = pyKey(name);
    if (!key || codepoints(key).length > look.longest) return {};
    // rules._own_hit: the person's own name for an exercise, then an own exercise by its exact name.
    var mine = own(look.mine || {}, nameKey(name)) || own(look.own_keys || {}, nameKey(name));
    if (mine && spotter.lists[list].indexOf(mine) >= 0) return { hit: mine };
    var ps = places(name);
    for (var k = 0; k < ps.length; k++) {
      var at = nameKey(ps[k]), word = own(look.words, at);
      if (look.logging && word) return { word: word };
      var hit = own(look.names, at) || own(look.aliases, at);
      if (hit) return { hit: hit };
      if (word) return { word: word };
    }
    return {};
  }

  function ratio(a, b) { // difflib.SequenceMatcher(None, a, b).ratio(), on code points; no junk below 200 items
    var b2j = Object.create(null), j;
    for (j = 0; j < b.length; j++) (b2j[b[j]] = b2j[b[j]] || []).push(j);
    function longest(alo, ahi, blo, bhi) {
      var besti = alo, bestj = blo, bestsize = 0, j2len = Object.create(null);
      for (var i = alo; i < ahi; i++) {
        var next = Object.create(null), js = b2j[a[i]] || [];
        for (var k = 0; k < js.length; k++) {
          var at = js[k];
          if (at < blo) continue;
          if (at >= bhi) break;
          var size = (j2len[at - 1] || 0) + 1;
          next[at] = size;
          if (size > bestsize) { besti = i - size + 1; bestj = at - size + 1; bestsize = size; }
        }
        j2len = next;
      }
      return [besti, bestj, bestsize];
    }
    var queue = [[0, a.length, 0, b.length]], matched = 0;
    while (queue.length) {
      var q = queue.pop(), m = longest(q[0], q[1], q[2], q[3]);
      if (!m[2]) continue;
      matched += m[2];
      if (q[0] < m[0] && q[2] < m[1]) queue.push([q[0], m[0], q[2], m[1]]);
      if (m[0] + m[2] < q[1] && m[1] + m[2] < q[3]) queue.push([m[0] + m[2], q[1], m[1] + m[2], q[3]]);
    }
    var total = a.length + b.length;
    return total ? 2 * matched / total : 1;
  }

  function closest(name, list) { // rules._closest: difflib.get_close_matches(key, texts, n=12, cutoff=0.5), then names
    var look = spotter[list], key = pyKey(name), b = codepoints(key);
    if (!key || b.length > look.longest) return [];
    var scored = [];
    look.close.forEach(function (pair) {
      var score = ratio(codepoints(pair[0]), b);
      if (score >= 0.5) scored.push([score, pair[0], pair[1]]);
    });
    scored.sort(function (x, y) { return y[0] - x[0] || (x[1] < y[1] ? 1 : x[1] > y[1] ? -1 : 0); });
    var out = [];
    scored.slice(0, look.shown * 4).forEach(function (s) { if (out.indexOf(s[2]) < 0) out.push(s[2]); });
    return out.slice(0, look.shown);
  }

  var readCache = { lift: Object.create(null), cardio: Object.create(null) };
  // How Spotter reads a name from the file: {how, suggestion, choices}. how: exact (a Spotter name as written: not
  // asked), read (a name or alias), picked (a plain word: log's pick), ask (a plain word log would ask about), closest
  // (not on the list: the closest names, the first filled in to be checked), none (nothing close).
  function readName(name, list) {
    var memo = readCache[list][name];
    if (memo) return memo;
    var out;
    if (spotter.lists[list].indexOf(name) >= 0) out = { how: "exact", suggestion: name, choices: [] };
    else if (list === "cardio" && own(STRAVA, norm(name)) && spotter.lists.cardio.indexOf(own(STRAVA, norm(name))) >= 0) {
      out = { how: "read", suggestion: own(STRAVA, norm(name)), choices: [] };
    } else {
      var found = find(name, list);
      if (found.hit) out = { how: "read", suggestion: found.hit, choices: [] };
      else if (found.word && found.word.pick) out = { how: "picked", suggestion: found.word.pick, choices: found.word.candidates };
      else if (found.word) out = { how: "ask", suggestion: "", choices: found.word.candidates };
      else {
        var near = closest(name, list);
        out = near.length ? { how: "closest", suggestion: near[0], choices: near } : { how: "none", suggestion: "", choices: [] };
      }
    }
    readCache[list][name] = out;
    return out;
  }

  function recordsOf(lift) { return own(spotter.lift.records || {}, lift) || "reps"; }

  // ------------------------------------------------------------ the person's own exercises (Stage 9, package PX-B)
  // A name Spotter's list does not take (closest or none) is kept as the person's own exercise unless they choose:
  // what it records is guessed from the file's columns, or as a Spotter export's own_exercises.csv says it.

  function keptName(name) { return String(name).split(/\s+/).filter(Boolean).join(" "); }
  function keepable(name) {
    var k = keptName(name);
    return !/[\n\r\t]/.test(String(name)) && k.length > 0 && codepoints(k).length <= OWN_LENGTH && !!nameKey(k) && /[\p{L}\p{N}]/u.test(k);
  }
  function fromFile(list, name) { return state.ownFile ? own(state.ownFile[list], name) : null; }
  function ownable(list, name) {
    var how = readName(name, list).how;
    return (how === "closest" || how === "none") && keepable(name);
  }
  function isShared(list, name) { return !!name && spotter.lists[list].indexOf(name) >= 0 && (spotter[list].own || []).indexOf(name) < 0; }
  function ownSetting(list, name) {
    var at = state.own[list];
    if (!at[name]) {
      var f = fromFile(list, name);
      at[name] = f ? { records: list === "lift" ? f.records : "", link: isShared(list, f.link) ? f.link : "", file: true, hidden: f.hidden }
        : { records: "", link: "", file: false };
    }
    return at[name];
  }
  // What a lift kept as the person's own records: as they chose, or as the file's own_exercises.csv says, else
  // guessed from the sets of it that reach the lift path: reps when any has reps, a distance with its time, a time.
  function ownRecords(name) {
    var o = ownSetting("lift", name);
    if (o.records) return o.records;
    var seen = (state.shapes || {})[name] || {};
    return seen.reps ? "reps" : seen.distance ? "distance and time" : seen.seconds ? "time" : "reps";
  }
  function liftShapes() { // each lift name's columns among its sets that hold a weight or reps
    var out = Object.create(null);
    state.entries.forEach(function (e) {
      if (e.kind !== "lift" || (e.shape && e.shape.kind === "none")) return;
      var at = function (f) { return e.fields.indexOf(f); }, ex = at("exercise");
      if (ex < 0) return;
      e.table.rows.forEach(function (r) {
        var cell = function (f) { return at(f) < 0 ? "" : String(r[at(f)] == null ? "" : r[at(f)]).trim(); };
        var name = String(r[ex] == null ? "" : r[ex]).trim(), reps = cell("reps") && number(cell("reps")) !== 0;
        if (!name) return;
        if (!cell("weight") && !reps) { // a hold of a name on neither list: its own lift records a time
          if (holdOf(name, { seconds: cell("seconds"), minutes: cell("minutes"), clock: cell("clock"), distance: cell("distance"), distance_m: cell("distance_m") })) {
            (out[name] || (out[name] = {})).seconds = true;
          }
          return;
        }
        var seen = out[name] || (out[name] = {});
        if (reps) seen.reps = true;
        if (cell("distance") || cell("distance_m")) seen.distance = true;
        if (cell("seconds") || cell("minutes") || cell("clock")) seen.seconds = true;
      });
    });
    return out;
  }
  // An own exercise hidden in a Spotter export with a manifest comes back hidden, as it was: it is sent with its
  // hidden mark (shown while the preview stands, so its rows match it, and hidden once they are imported). Only such
  // an export sends the mark: never another app's file or pasted rows, and the server refuses it from them.
  function hiddenKept(list, name) {
    var f = fromFile(list, name);
    return !!(f && f.hidden && state.source === "spotter" && state.manifest && !state.pasted);
  }
  // The rows a name kept as own goes in under: the name as Spotter keeps it, its spaces folded.
  function sentName(list, name, chosen) { return chosen === OWN ? keptName(name) : chosen; }

  // A Spotter export's own_exercises.csv: each own exercise (name, kind, records, link, hidden) and each own name.
  // Only those: never its revisions, times or any id, which belong to the account it came from.
  function ownFileOf(entries) {
    var out = { lift: Object.create(null), cardio: Object.create(null) }, aliases = [], dropped = 0;
    entries.forEach(function (e) {
      if (!e.shape || !e.shape.own) return;
      var h = e.table.headers.map(norm);
      e.table.rows.forEach(function (r) {
        var at = function (k) { var i = h.indexOf(k); return i < 0 ? "" : String(r[i] == null ? "" : r[i]).trim(); };
        var row = at("row"), name = at("name"), kind = at("kind");
        if (!name) return;
        if (row === "exercise" && (kind === "lift" || kind === "cardio")) {
          out[kind][name] = { records: kind === "lift" ? (own(RECORDS_WORDS, at("records")) ? at("records") : "reps") : "",
            link: at("linked_to"), hidden: /^true$/i.test(at("hidden")) };
        } else if (row === "alias" && at("alias_for")) aliases.push({ words: name, target: at("alias_for") });
        else dropped++;
      });
    });
    // An own exercise the person merged into another is hidden, and its name is kept as their name for that other
    // one (exercises_own.merge_into): it comes back as that name, never as a separate exercise again.
    ["lift", "cardio"].forEach(function (kind) {
      Object.keys(out[kind]).forEach(function (name) {
        if (out[kind][name].hidden && aliases.some(function (a) { return nameKey(a.words) === nameKey(name) && a.target !== name; })) delete out[kind][name];
      });
    });
    var kept = [];
    aliases.forEach(function (a) {
      var list = out.lift[a.target] || spotter.lists.lift.indexOf(a.target) >= 0 ? "lift" :
        out.cardio[a.target] || spotter.lists.cardio.indexOf(a.target) >= 0 ? "cardio" : null;
      if (list && keepable(a.words)) kept.push({ words: a.words, target: a.target, list: list });
      else dropped++;
    });
    return { exercises: out, aliases: kept, dropped: dropped };
  }

  // ------------------------------------------------------------ dates

  function pad(n, w) { var s = String(n); while (s.length < w) s = "0" + s; return s; }
  function daysIn(y, m) { return new Date(Date.UTC(y, m, 0)).getUTCDate(); }
  // A month's name or its short form in any of LANGUAGES, or null: never one two months could be. Each word is read once.
  var monthsRead = Object.create(null);
  function month(word) {
    var w = plainLetters(norm(word));
    if (monthsRead[w] !== undefined) return monthsRead[w];
    var hits = Object.create(null);
    if (w.length >= 3) Object.keys(LANGUAGES).forEach(function (l) {
      LANGUAGES[l].months.split(" ").forEach(function (name, k) { if (plainLetters(name).indexOf(w) === 0) hits[k + 1] = true; });
      Object.keys(LANGUAGES[l].short).forEach(function (s) { if (plainLetters(s) === w) hits[LANGUAGES[l].short[s]] = true; });
    });
    var found = Object.keys(hits);
    return (monthsRead[w] = found.length === 1 ? +found[0] : null);
  }

  // The person's time zone: as Spotter holds it when the page is given it (the names data's zone), else this
  // device's. A file's local time is sent with that zone's offset at that moment, and a UTC time is placed on that
  // zone's day, as Spotter reads them (imports._date).
  var ZONE = (typeof spotter.zone === "string" && spotter.zone) || "";
  var zoneClocks = Object.create(null);
  function wallOf(ms, zone) { // the wall clock in the person's zone, or in the one named, at an instant, as milliseconds read as UTC
    var name = zone || ZONE;
    if (!zoneClocks[name]) {
      var opts = { hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" };
      try { zoneClocks[name] = new Intl.DateTimeFormat("en-US", name ? Object.assign({ timeZone: name }, opts) : opts); } catch (e) { zoneClocks[name] = new Intl.DateTimeFormat("en-US", opts); }
    }
    var p = {};
    zoneClocks[name].formatToParts(new Date(ms)).forEach(function (x) { p[x.type] = x.value; });
    return Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour % 24, +p.minute, +p.second);
  }
  function offsetOf(wall) { // the zone's offset in minutes at a wall-clock time (milliseconds read as UTC)
    var off = wallOf(wall) - wall, at = wall - off, again = wallOf(at) - at;
    if (again !== off) off = again;
    return Math.round(off / 60000);
  }
  function offsetText(minutes) {
    var sign = minutes < 0 ? "-" : "+", m = Math.abs(minutes);
    return sign + pad(Math.floor(m / 60), 2) + ":" + pad(m % 60, 2);
  }
  function thisYear() { return new Date(wallOf(Date.now())).getUTCFullYear(); } // in the person's zone

  // A time after a date, in every format: 20:50, 20:50:05, 20:50:05.25, 8:50 PM, 8:50 p.m., after a space, a comma or
  // a T. Its groups: hour, minute, second, fraction of a second, and AM or PM.
  var TIME = "(?:(?:,?\\s+|T)(\\d{1,2}):(\\d{2})(?::(\\d{2})(?:[.,](\\d+))?)?\\s*([ap]\\.?m\\.?)?)?";
  // A month written in words, in any of LANGUAGES, with a day's name before the date or none: 1. Dez. 2026, 3 de
  // diciembre de 2026, 1er juin 2026, mar. 3 août 2026, 29-Apr-2026.
  var WORD = "(\\p{L}{3,12})\\.?", DAY_NAME = "(?:\\p{L}{2,12}\\.?,?\\s+)?", DAY = "(\\d{1,2})(?:st|nd|rd|th|er|\\.|\\u00ba|\\u00aa)?", OF = "(?:(?:de|del|di|of)\\s+)?";
  var DATE_RES = {
    // 2026-04-29, 2026/04/29 or 2026.04.29, one mark throughout, and a zone offset kept as written
    iso: new RegExp("^(\\d{4})([-/.])(\\d{1,2})\\2(\\d{1,2})" + TIME + "\\s*(Z|[+-]\\d{2}:?\\d{2})?$", "i"),
    dmy_text: new RegExp("^" + DAY_NAME + DAY + "(?:\\s+|[-/]|(?<=\\.))" + OF + WORD + "(?:,?\\s+|[-/])" + OF + "(\\d{4})" + TIME + "$", "iu"),
    mdy_text: new RegExp("^" + DAY_NAME + WORD + "\\s+" + DAY + ",?\\s+(\\d{4})" + TIME + "$", "iu"),
    long: new RegExp("^(\\d{1,2})[/.\\-](\\d{1,2})[/.\\-](\\d{4})" + TIME + "$", "i"),
    short: new RegExp("^(\\d{1,2})[/.\\-](\\d{1,2})[/.\\-](\\d{2})" + TIME + "$", "i")
  };
  // keep: a time as written in the person's own time is sent with its zone's offset, not dropped (a weigh-in's).
  function parseDate(raw, format, zone, keep) {
    var s = String(raw || "").trim(), m, y, mo, d, at = 4, hh = null, mi = 0, ss = 0, part = "", offset = null;
    if (!s) return null;
    if (format === "iso") {
      m = DATE_RES.iso.exec(s);
      if (!m) return null;
      y = +m[1]; mo = +m[3]; d = +m[4]; at = 5;
      if (m[10]) offset = m[10].toUpperCase() === "Z" ? "Z" : m[10].replace(/^([+-]\d{2}):?(\d{2})$/, "$1:$2");
    } else if (format === "dmy_text" || format === "mdy_text") {
      m = DATE_RES[format].exec(s);
      if (!m) return null;
      if (format === "dmy_text") { d = +m[1]; mo = month(m[2]); } else { mo = month(m[1]); d = +m[2]; }
      y = +m[3];
    } else if (format === "dmy" || format === "mdy" || format === "dmy2" || format === "mdy2") {
      var dayFirst = format.charAt(0) === "d";
      m = DATE_RES[/2$/.test(format) ? "short" : "long"].exec(s);
      if (!m) return null;
      d = +(dayFirst ? m[1] : m[2]); mo = +(dayFirst ? m[2] : m[1]); y = (/2$/.test(format) ? 2000 : 0) + +m[3];
    } else return null;
    if (m[at] !== undefined) {
      hh = +m[at]; mi = +m[at + 1]; ss = +(m[at + 2] || 0);
      // a fraction of a second is kept, to a millionth, as Spotter keeps it: two entries of one second stay in order
      part = (m[at + 3] || "").slice(0, 6).replace(/0+$/, "");
      if (part) part = "." + (part.length > 3 ? (part + "00").slice(0, 6) : (part + "00").slice(0, 3));
      if (m[at + 4]) { // 12-hour time: 12 AM is 0:00, 12 PM is 12:00
        if (hh < 1 || hh > 12) return null;
        hh = (hh % 12) + (/^p/i.test(m[at + 4]) ? 12 : 0);
      }
    }
    if (!mo || mo > 12 || d < 1 || d > daysIn(y, mo) || y < 1000) return null;
    if (hh !== null && (hh > 23 || mi > 59 || ss > 59)) return null;
    var day = pad(y, 4) + "-" + pad(mo, 2) + "-" + pad(d, 2);
    if (hh === null) return day;
    var time = "T" + pad(hh, 2) + ":" + pad(mi, 2) + ":" + pad(ss, 2) + part;
    if (offset) return day + time + offset;
    if (zone === "utc") return day + time + "Z";
    if (keep) return day + time + offsetText(offsetOf(Date.UTC(y, mo - 1, d, hh, mi, ss)));
    return day;
  }

  // The format that reads the most dates of the column. Day first or month first is told from the values: a first
  // number past 12 is a day, a second number past 12 is a day. When the two read as many dates as each other, at the
  // most any format reads, and give other days, it cannot be told: "" (the person chooses), even when some rows read
  // in neither (a Total row, a year of 4 digits among years of 2). A tie never falls to a default (rule 1).
  function guessFormat(values) {
    var shown = values.filter(function (v) { return String(v).trim(); });
    if (!shown.length) return "iso";
    var order = ["iso", "dmy_text", "mdy_text", "dmy", "mdy", "dmy2", "mdy2"], reads = {};
    order.forEach(function (f) { reads[f] = shown.filter(function (v) { return parseDate(v, f, "utc") !== null; }).length; });
    var most = Math.max.apply(null, order.map(function (f) { return reads[f]; }));
    if (!most) return "iso";
    var best = order.filter(function (f) { return reads[f] === most; });
    var pairs = [["dmy", "mdy"], ["dmy2", "mdy2"]];
    for (var p = 0; p < pairs.length; p++) {
      var a = pairs[p][0], b = pairs[p][1];
      if (best.indexOf(a) >= 0 && best.indexOf(b) >= 0) {
        var differ = shown.some(function (v) {
          var x = parseDate(v, a, "utc"), y = parseDate(v, b, "utc");
          return x !== null && y !== null && x !== y;
        });
        return differ ? "" : a;
      }
    }
    return best[0];
  }

  // ------------------------------------------------------------ the mapping step

  var state = null; // {tables: [{table, shape, kind, fields, format, zone, options, from}], units, names, meals, source}

  function examplesOf(table, col) {
    var out = [];
    for (var r = 0; r < table.rows.length && out.length < 3; r++) {
      var v = table.rows[r][col];
      if (v !== undefined && String(v).trim()) out.push(String(v).trim().slice(0, 40));
    }
    return out;
  }

  function labelOf(table, col) {
    var name = table.headers[col] || "Column " + (col + 1), before = 0;
    for (var k = 0; k < col; k++) if (norm(table.headers[k]) === norm(name)) before++;
    return before ? name + " (" + (before + 1) + ")" : name;
  }

  // ---------------------------------------------------------------- the first guess for a file no shape knows
  // Each column is scored for each field from its name (the unit in it read apart) and, where the name says little,
  // from its values; each field then goes to the column that fits it best, once. The kind of the file is guessed from
  // all its columns together. A time column whose unit neither its name nor its values tell is never guessed: the
  // page asks (asks). Nothing here names an app.

  function valuesOf(table, col, most) { // a column's first values that are not blank, 200 unless said
    var out = [];
    for (var r = 0; r < table.rows.length && out.length < (most || 200); r++) {
      var v = table.rows[r][col];
      if (v !== undefined && String(v).trim()) out.push(String(v).trim());
    }
    return out;
  }
  function share(values, test) { return values.length ? values.filter(test).length / values.length : 0; }
  function isExercise(v) { // a name, an alias or a gym word Spotter knows, of either list
    return /\p{L}{3}/u.test(v) && v.length <= 80 && ["lift", "cardio"].some(function (list) { var f = find(v, list); return !!(f.hit || f.word); });
  }
  function isMeal(v) { return !!own(MEALS, norm(v)) || norm(v) === "total"; }
  function isClock(v) { return clockSeconds(v) !== null && !/^\d+(\.\d+)?$/.test(String(v).trim()); }
  // A value that reads as a time of day as well as a time taken: 07:30, 18:05:00 (two-digit hours to 23), or with am
  // or pm. 0:28:15 and 28:15 are no time of day.
  function isTimeOfDay(v) {
    var s = String(v).trim();
    return /^([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?$/.test(s) || /^(1[0-2]|0?\d):[0-5]\d(:[0-5]\d)?\s*[ap]\.?m\.?$/i.test(s);
  }

  // Per column: {fits: {field: score} for the fields a column's name or values fit and its unit allows, evidence:
  // every field its name fits (the file's kind is told from them), refused: {field: why} where its name names a unit
  // the field does not take, ask: what to ask when two readings of it cannot be told apart (seconds or minutes, a
  // time of day or a time taken)}.
  function isAmPm(v) { return /\d\s*[ap]\.?m\.?$/i.test(String(v).trim()); }
  function columnFits(table, col) {
    // a name in another language is read as the English word it means (LANGUAGES), and said (translated)
    var header = table.headers[col], english = table.headerless ? null : inEnglish(header);
    if (english) header = english;
    var parts = headerParts(header), h = parts.base, full = norm(header), unit = parts.unit;
    var values = table.headerless ? valuesOf(table, col) : null, fits = Object.create(null), ask = null, timeOfDay = false;
    function fit(field, score) { if (!fits[field] || fits[field] < score) fits[field] = score; }
    var lazyValues = function () { return values || (values = valuesOf(table, col)); };
    if (table.headerless) {
      if (share(lazyValues(), isDate) > 0.9) fit("date", 9);
      return { fits: fits, evidence: fits, refused: Object.create(null), ask: null };
    }
    if (/^(date|day|start_time|start time|start|activity date|timestamp|datetime|date time|when|logged at|recorded at)$/.test(full) || /\bdate\b/.test(full)) fit("date", 10);
    if (/^(exercise|exercise name|exercise_title|exercise title|ex|exer|lift|movement|activity type|activity|sport|workout type)$/.test(h)) fit("exercise", 10);
    else if (/exercise/.test(h)) fit("exercise", 7);
    if (/^(reps?|repetitions|rep count|no of reps)$/.test(h)) fit("reps", 10);
    else if (/^reps?\b/.test(h)) fit("reps", 7);
    if (/^(sets|set count|number of sets|no of sets|num sets)$/.test(h)) fit("sets", 10);
    if (/^(weight|wt|load|kg|kgs|lb|lbs|st|stones?|weight lifted|body weight|bodyweight)$/.test(h)) fit("weight", 10);
    else if (/weight/.test(h) && !/goal|target/.test(h)) fit("weight", 6);
    if (/^(distance|dist|km|miles?)$/.test(h)) fit(unit === "m" ? "distance_m" : "distance", 10);
    else if (/distance/.test(h)) fit(unit === "m" ? "distance_m" : "distance", 6);
    if (unit === "m" && /distance|dist/.test(h)) fit("distance", 5);
    if (/^(incline|incline %|incline pct|grade)$/.test(h) || /incline/.test(h)) fit("incline_pct", 8);
    if (/^(speed|avg speed|average speed)$/.test(h)) fit("speed", 8);
    if (/^(calories|kcal|energy|cals?|calories kcal|energy kcal|food energy)$/.test(h) || unit === "kcal" && /calor|energy|^$/.test(h)) fit("kcal", 9);
    else if (/kcal|calories|energy/.test(full) && !/burn|goal|target|budget/.test(full)) fit("kcal", 6);
    if (/^(meal|meal name|meal type|group)$/.test(h)) fit("meal", 10);
    if (/^(description|food|food name|name|item|food item|product|title|food description)$/.test(h)) fit("description", h === "title" ? 5 : 9);
    else if (/food|description/.test(h)) fit("description", 6);
    // a food's macros in grams, where the name is plain (Protein, Carbs, Fat (g)); never a part of one, such as
    // Saturated Fat or Net Carbs
    if (!unit || takes("protein_g", unit)) {
      if (/^(protein|proteins|total protein)$/.test(h)) fit("protein_g", 9);
      if (/^(carbs|carb|carbohydrates?|total carbs|total carbohydrates?)$/.test(h)) fit("carbs_g", 9);
      if (/^(fat|fats|total fat)$/.test(h)) fit("fat_g", 9);
    }
    if (/^(portion|portion size|serving|servings|serving size|quantity|qty)$/.test(h)) fit("portion", 7);
    if (/^(units?|serving units?|portion units?)$/.test(h)) fit("portion_unit", 7);
    // a column of unit words names the unit of its row's numbers, in every kind of file but food (a portion's unit)
    if (/^(units?|unit of measure|uom|(weight|distance|length|measurement|amount|value|water|sleep|time|duration)[ _]units?)$/.test(h) &&
        share(lazyValues(), tokenOf) > 0.5) fit("unit", 7);
    if (/^(notes?|comments?|remarks?)$/.test(h)) fit("notes", 10);
    else if (/notes?\b|comment/.test(h)) fit("notes", 5);
    if (/^(avg hr|average heart rate|avg heart rate|heart rate|hr|avg_hr|average hr|mean hr|avg bpm)$/.test(full) || (unit === "bpm" && !/max|min|resting/.test(h))) fit("avg_hr", 10);
    if (/^(workout|workout name|session|session name|routine|workout title)$/.test(h)) fit("workout", 8);
    else if (/^title$/.test(h)) fit("workout", 4);
    // an id of the session or workout a set belongs to: sets with the same go together, so two sessions on one day
    // stay two (rule 4)
    if (/^(session[ _]?id|session number|workout[ _]?id|workout number|workout no)$/.test(full)) fit("workout", 9);
    if (/^(set type|set_type)$/.test(h)) fit("set_type", 10);
    if (/warm.?up/.test(h) && share(lazyValues(), function (v) { return /^(true|false|yes|no|y|n|0|1)$/i.test(v); }) > 0.9) fit("warmup", 9);
    if (/^(id|activity id|.*_id|.* id)$/.test(full)) fit("source_id", 4);
    // body
    if (/waist/.test(h) && !/ratio|hip/.test(h)) fit("waist", 9);
    if (/^hips?\b/.test(h)) fit("hips", 9);
    if (/^chest\b/.test(h)) fit("chest", 9);
    if (/^(arm|arms|bicep|biceps|left bicep|upper arm)\b/.test(h)) fit("arm", 8);
    if (/^(thigh|thighs|left thigh)\b/.test(h)) fit("thigh", 8);
    if (/^(steps|step count|daily steps)$/.test(h)) fit("steps", 9);
    // a time of day beside the date: with AM or PM it is that and nothing else. 07:30 alone could be a time taken too,
    // so it is guessed only for a file whose rows take no time (weigh-ins, food: timeOfDay), and asked for the others.
    if (/^(time|time of day|clock|start time|start)$/.test(h)) {
      var clockValues = lazyValues();
      if (clockValues.length && share(clockValues, isAmPm) > 0.5 && share(clockValues, isTimeOfDay) > 0.9) fit("time", 9);
      else if (clockValues.length && share(clockValues, isTimeOfDay) > 0.9) timeOfDay = true;
    }
    // a time: its unit from the name, else from the values, else asked
    var timeName = /^(time|duration|elapsed|elapsed time|moving time|total time|length|seconds|secs?|minutes|mins?|time_s|duration_seconds|time in seconds|time in minutes|exercise minutes)$/.test(h);
    if (timeName && !fits.time) {
      var named = unit || (/^(seconds|secs?|time_s|duration_seconds)$/.test(h) ? "s" : /^(minutes|mins?|exercise minutes)$/.test(h) ? "min" : null);
      if (named === "s") fit("seconds", 10);
      else if (takes("minutes", named) && !(named === "m" && h === "length")) fit("minutes", 10); // hours too: turned into minutes
      else {
        var tv = lazyValues(), plainTime = /^(time|start|start time|time of day|clock)$/.test(h);
        // a column named only Time whose every value could be a time of day (07:30) is that or a time taken: asked
        if (plainTime && tv.length && share(tv, isTimeOfDay) > 0.9) ask = "clock";
        else if (tv.length && share(tv, isClock) > 0.9) fit("clock", 9);
        else if (tv.length && share(tv, function (v) { return /^[-+]?\d+(\.\d+)?$/.test(v); }) > 0.9) ask = "time";
        else if (tv.length && share(tv, isClock) > 0.5) fit("clock", 6);
      }
    }
    // values that say what a column is when its name does not
    if (!fits.meal && /^(type|category|time of day|meal time|occasion|when)$/.test(h) && share(lazyValues(), isMeal) > 0.8) fit("meal", 9);
    if (!fits.meal && !fits.date && !fits.exercise && !fits.description && share(lazyValues(), isMeal) > 0.9) fit("meal", 7);
    if (!Object.keys(fits).length && !ask && share(lazyValues().slice(0, 50), isExercise) > 0.5) fit("exercise", 6);
    // a unit its name names that a field does not take: never read as that field unsaid (rule 2)
    var usable = Object.create(null), refused = Object.create(null);
    Object.keys(fits).forEach(function (f) {
      var trouble = unitTrouble(table.headers[col], f); // said with the column's own name
      if (trouble && trouble.kind === "refuse") refused[f] = trouble.text;
      else usable[f] = fits[f];
    });
    return { fits: usable, evidence: fits, refused: refused, ask: ask, timeOfDay: timeOfDay, translated: !!english };
  }

  // The kind of a file from all its columns: sets of reps or sets are lifts; an activity with a distance or a time is
  // cardio, whatever calories it also shows; calories with a meal or a food's name are food; a weight or a body size
  // with no exercise is a weigh-in. A file none fits is left out until the person says what its rows are.
  function guessKind(table, all) {
    if (table.headerless) return "body";
    // a column's name counts toward its file's kind even where its unit keeps it from being read (Energy (kJ) is
    // still a food file's)
    var has = function (field) { return all.some(function (c) { return (c.evidence || c.fits)[field]; }); };
    var activity = table.headers.some(function (x) { return /activity type|^activity$|^sport$|^type$/.test(norm(x)); });
    var time = has("seconds") || has("minutes") || has("clock") || all.some(function (c) { return c.ask === "time" || c.ask === "clock"; });
    if (has("reps") || has("sets")) return "lift";
    if ((has("exercise") || activity) && (has("distance") || has("distance_m") || time)) return "cardio";
    if (has("exercise") && has("weight")) return "lift";
    if (has("kcal") && (has("meal") || has("description"))) return "food";
    if ((has("distance") || has("distance_m")) && time) return "cardio";
    if (has("kcal")) return "food";
    // a file with an exercise in it, or with rows that look like one (namedRows), is never taken as weigh-ins: a lift of
    // 100 kg would be a body weight of 100 kg. The person says what its rows are.
    if (has("exercise") || namedRows(table, all)) return "none";
    if (has("weight") || has("waist") || has("hips") || has("chest") || has("arm") || has("thigh") || has("steps")) return "body";
    return "none";
  }

  // Whether a file's rows look like sets under names the page cannot read (a language not in LANGUAGES): a column no
  // field fits holds words, with different ones on one day, and another holds small whole numbers.
  function namedRows(table, all) {
    var plain = function (c) { return !Object.keys(all[c].evidence || all[c].fits).length; };
    var dateCol = all.map(function (c) { return c.fits.date || 0; }).reduce(function (best, s, c, list) { return s > (list[best] || 0) ? c : best; }, 0);
    var cols = table.headers.map(function (_, c) { return c; }).filter(plain), rows = table.rows.slice(0, 200);
    if (!cols.some(function (c) { return share(valuesOf(table, c), function (v) { return /^\d{1,3}$/.test(v); }) > 0.9; })) return false;
    return cols.some(function (c) {
      if (share(valuesOf(table, c), function (v) { return /\p{L}{3}/u.test(v) && !isDate(v); }) < 0.9) return false;
      var first = Object.create(null);
      return rows.some(function (r) {
        var day = String(r[dateCol] || "").trim(), v = norm(r[c]);
        if (!day || !v) return false;
        if (first[day] === undefined) first[day] = v;
        return first[day] !== v;
      });
    });
  }

  // Two columns of one weight, {stones, pounds}, the pounds beside a column of stones (Weight (st) and Weight (lb),
  // Stone and Pounds, in either order), or null. The stones are a weight column in stones by its name or, where its name
  // says no unit, by most of its cells (12 st). The pounds are a column in pounds, by its name, of a weight or of the stones column's own name, whose numbers
  // are all under 14, beside stones that are mostly whole. A column of whole weights in pounds (172) is the same weight
  // again, not its pounds: one of the two is read, as for any two weight columns.
  function poundsBeside(table, all) {
    if (table.headerless) return null;
    var stones = all.map(function (c, col) {
      var named = headerParts(table.headers[col]).unit;
      return c.fits.weight && (named ? named === "st" : share(valuesOf(table, col), function (v) { return quantity(v, "weight_unit").unit === "st"; }) > 0.5) ? col : -1;
    }).filter(function (c) { return c >= 0; })[0];
    if (stones === undefined) return null;
    var whole = share(valuesOf(table, stones), function (v) { return /^\d{1,3}(\.0*)?(\s*st(ones?)?)?$/i.test(v); });
    if (whole <= 0.5) return null;
    var name = headerParts(table.headers[stones]).base;
    for (var col = 0; col < all.length; col++) {
      var full = norm(table.headers[col]), parts = headerParts(full), said = /^(.*?)[\s_]*\bpounds?$/.exec(full);
      var base = parts.unit === "lb" ? parts.base : said && !parts.unit ? said[1].trim() : null;
      if (col === stones || base === null || !(base === "" || base === name || /^(lbs?|pounds?|weight|wt|load|body ?weight)$/.test(base))) continue;
      var values = valuesOf(table, col, Infinity);
      if (values.length && values.every(function (v) { var q = quantity(v, "weight_unit"); return q.kind === "number" && (!q.unit || q.unit === "lb") && q.n >= 0 && q.n < 14; })) return { stones: stones, pounds: col };
    }
    return null;
  }

  // {kind, fields, asks}: each field to the column that fits it best (a higher score, then the earlier column), once.
  function guessFields(table, kind) {
    var all = table.headers.map(function (_, col) { return columnFits(table, col); });
    var asked = !!kind, sets = false;
    if (!kind) kind = guessKind(table, all);
    if (!asked && kind === "none") sets = all.some(function (c) { return (c.evidence || c.fits).exercise; }) || namedRows(table, all);
    var allowed = ["date", "time", "source_id"].concat(FIELDS[kind] || []);
    if (kind === "cardio" && allowed.indexOf("distance_m") < 0) allowed.push("distance_m");
    var offers = [], beside = allowed.indexOf("weight_lb") >= 0 ? poundsBeside(table, all) : null;
    all.forEach(function (c, col) {
      if (beside && col === beside.pounds) return; // never a weight of its own: given with its stones, below
      // 07:30 in a weigh-in or food file is the time of day: neither has a time taken
      if (c.timeOfDay && (kind === "body" || kind === "food")) offers.push({ col: col, field: "time", score: 8 });
      Object.keys(c.fits).forEach(function (f) {
        var field = f;
        if (kind === "cardio" && f === "distance_m") field = "distance"; // a cardio distance in metres: its file's unit is m
        if (allowed.indexOf(field) >= 0) offers.push({ col: col, field: field, score: c.fits[f] });
      });
    });
    offers.sort(function (a, b) { return b.score - a.score || a.col - b.col; });
    var fields = table.headers.map(function () { return "skip"; }), taken = Object.create(null);
    offers.forEach(function (o) {
      if (fields[o.col] !== "skip" || (taken[o.field] && o.field !== "unit")) return; // each unit column names its own numbers' unit
      if ((o.field === "seconds" || o.field === "minutes" || o.field === "clock") && (taken.seconds || taken.minutes || taken.clock)) return;
      fields[o.col] = o.field;
      taken[o.field] = true;
    });
    if (beside && fields[beside.stones] === "weight") fields[beside.pounds] = "weight_lb"; // else the weight is another column's
    var asks = [], timed = taken.seconds || taken.minutes || taken.clock;
    var moving = kind !== "body" && kind !== "food" && kind !== "none";
    all.forEach(function (c, col) {
      if (fields[col] !== "skip") return;
      var label = labelOf(table, col);
      // a reading the page cannot choose between is asked, never guessed (rule 1)
      if (c.ask === "time" && moving) {
        asks.push({ col: col, text: label + ": the page cannot tell whether its numbers are seconds or minutes. Choose Time in seconds or Time in minutes for it" +
          (timed ? ", or leave it out: another column already gives the time." : ".") });
      } else if (c.ask === "clock" && moving) {
        asks.push({ col: col, text: label + " could be the time of day each entry started or how long it took, and the two give other numbers. " +
          (timed ? "Another column gives how long each took, so this one is left out." : "Choose Time written as 0:28:15 for it only if it is how long each took.") +
          " Choose Time of day, read with the date, if it is when each started." });
      }
      // a column whose name names a unit its field does not take: left out, and said (rule 2)
      Object.keys(c.refused).forEach(function (f) {
        if ((FIELDS[kind] || []).indexOf(f) >= 0 && !asks.some(function (a) { return a.col === col; })) asks.push({ col: col, text: c.refused[f] });
      });
    });
    // a file guessed from column names in another language: the person confirms the columns first (wordsOk)
    var translated = all.some(function (c, col) { return c.translated && fields[col] !== "skip"; });
    return { kind: kind, fields: fields, asks: asks, translated: translated, sets: sets };
  }

  // A saved mapping for a file: by its column names, or for a file with no header row by each column's place and
  // kind of values. found.exact: the column names are the file's own; a headerless file's is only offered.
  function memoFits(memo, table) { // a saved mapping is used only when it is whole for this file's columns
    return Array.isArray(memo.fields) && memo.fields.length === table.headers.length &&
      memo.fields.every(function (f) { return typeof f === "string" && own(FIELD_WORDS, f) !== null; });
  }
  function savedFor(table) {
    var key = table.headerless ? table.signature : table.headers;
    for (var k = 0; k < saved.length; k++) {
      var m = saved[k];
      if (m && Array.isArray(m.headers) && m.headers.length === key.length &&
          m.headers.every(function (h, i) { return h === key[i]; })) return m;
    }
    return null;
  }

  // Units belong to columns (rule 2): each mapped column that holds numbers in a unit the person may choose is a slot,
  // {entry, col, group}. A metric column (a biometrics file) is a slot of weights and one of body sizes. Each slot's
  // unit is the person's choice, else what the file's saved mapping says, else what the column's own name says, else
  // the file's shape, else the unit most of its numbers carry beside them (60kg), else the unit its rows name beside
  // a metric; else it is asked. A column's unit never fills another column's.
  function slotsOf(e) {
    var out = [];
    if (e.kind === "none" || (e.shape && e.shape.kind === "none")) return out;
    e.fields.forEach(function (f, col) {
      if (f === "metric") { out.push({ entry: e, col: col, group: "weight_unit" }, { entry: e, col: col, group: "length_unit" }); return; }
      var g = groupOf(f);
      if (g) out.push({ entry: e, col: col, group: g });
    });
    return out;
  }
  function slotKey(group, col) { return group + ":" + col; }
  function unitAt(entry, group, col) { return entry.colUnits[slotKey(group, col)] || ""; }
  function savedUnit(entry, group, col) {
    var saved = entry.savedUnits;
    if (!saved) return "";
    var v = own(saved, group + "_" + col) || own(saved, group);
    return typeof v === "string" && GROUP_UNITS[group].indexOf(v) >= 0 ? v : "";
  }
  function valueUnits(table, col, group) { // the units a column's numbers carry beside them: [[unit, rows], ...]
    var seen = Object.create(null), order = [];
    table.rows.forEach(function (r) {
      var q = quantity(r[col], group);
      if ((q.kind === "number" || q.kind === "range") && q.unit) {
        var u = q.unit === "st_lb" ? "st" : q.unit; // 12 st 4 lb is in stones, as 12 st is
        if (!seen[u]) { seen[u] = 0; order.push(u); }
        seen[u]++;
      }
    });
    return order.map(function (u) { return [u, seen[u]]; });
  }
  function slotDefault(entry, group, col) {
    var table = entry.table, f = entry.fields[col], header = table.headerless ? "" : table.headers[col];
    var kept = savedUnit(entry, group, col);
    if (kept) return kept;
    if (f !== "metric") {
      var trouble = unitTrouble(header, f);
      if (trouble) return ""; // a unit Spotter does not take for it: asked, never filled
      var named = unitOfHeader(header, f);
      if (named) return named;
    }
    var shaped = entry.shape && entry.shape.units ? own(entry.shape.units, group) : null;
    if (shaped) return shaped;
    var carried = valueUnits(table, col, group);
    if (carried.length) return carried.reduce(function (a, b) { return b[1] > a[1] ? b : a; })[0];
    if (f === "metric") {
      var unitCol = entry.fields.indexOf("unit"), counts = Object.create(null), best = "";
      if (unitCol >= 0) table.rows.forEach(function (r) {
        var target = metricOf(r[col]), u = takes(group, tokenOf(r[unitCol]));
        if (target && unitField(target) === group && u) {
          counts[u] = (counts[u] || 0) + 1;
          if (!best || counts[u] > counts[best]) best = u;
        }
      });
      return best;
    }
    var beside = Object.create(null), most = ""; // else the unit most of its rows name in a unit column of the file
    entry.fields.forEach(function (x, c) {
      if (x === "unit") table.rows.forEach(function (r) {
        var u = String(r[col] == null ? "" : r[col]).trim() ? takes(group, tokenOf(r[c])) : null;
        if (!u) return;
        beside[u] = (beside[u] || 0) + 1;
        if (!most || beside[u] > beside[most]) most = u;
      });
    });
    return most;
  }
  // Each slot's unit worked out again after a change: a choice the person made stays while its column keeps its field.
  function fileUnits(entry) {
    var units = Object.create(null);
    slotsOf(entry).forEach(function (s) {
      var key = slotKey(s.group, s.col), chosen = own(entry.chosen, key);
      units[key] = chosen !== null && chosen !== undefined ? chosen : slotDefault(entry, s.group, s.col);
    });
    entry.colUnits = units;
    entry.mixed = [];
    slotsOf(entry).forEach(function (s) {
      if (entry.fields[s.col] === "metric") return;
      var counts = valueUnits(entry.table, s.col, s.group);
      if (counts.length > 1) entry.mixed.push({ col: s.col, counts: counts });
    });
    numberReadings(entry);
    entry.jumps = Object.create(null);
    if (entry.kind === "body" && !leftOutFile(entry)) entry.fields.forEach(function (f, col) {
      var jump = f === "weight" ? jumpsOf(entry, col) : null;
      if (jump) entry.jumps[col] = jump;
      else delete entry.jumpChoice[col];
      // the other unit chosen while the column was in kg or lb: stones have no other, so it is asked again
      if (entry.jumpChoice[col] === "other" && noOther(unitAt(entry, "weight_unit", col))) delete entry.jumpChoice[col];
    });
  }

  // A weigh-in column with no unit in its name or its cells whose numbers jump as if the unit changed partway (80.5,
  // then 177.2): the smaller run of rows is named, with its row numbers and numbers, and the person says what they are
  // in before anything is sent: the column's unit, the other one, or left out (rule 1). Null when nothing jumps.
  function jumpsOf(entry, col) {
    var table = entry.table, header = table.headerless ? "" : table.headers[col];
    if (unitOfHeader(header, "weight") || unitTrouble(header, "weight") || valueUnits(table, col, "weight_unit").length) return null;
    if (entry.shape && entry.shape.units) return null;
    var values = [];
    table.rows.forEach(function (r, i) {
      var n = number(plainCell(entry, r, col));
      if (n !== null && n > 0) values.push({ i: i, n: n, text: String(r[col]).trim() });
    });
    if (values.length < 4) return null;
    var sorted = values.slice().sort(function (a, b) { return a.n - b.n; }), cut = -1, widest = 0;
    for (var k = 1; k < sorted.length; k++) {
      var gap = sorted[k].n / sorted[k - 1].n;
      if (gap > widest) { widest = gap; cut = k; }
    }
    if (widest < 1.6) return null;
    var low = sorted.slice(0, cut), high = sorted.slice(cut);
    var apart = middle(high) / middle(low);
    if (apart < 1.9 || apart > 2.6) return null; // about 2.2: a kg number read beside a lb one
    var firstIn = function (side) { return side.some(function (v) { return v.i === values[0].i; }); };
    var odd = high.length < low.length ? high : low.length < high.length ? low : (firstIn(low) ? high : low);
    var rest = odd === high ? low : high;
    odd.sort(function (a, b) { return a.i - b.i; });
    return { rows: odd.map(function (v) { return v.i; }), texts: odd.map(function (v) { return v.text; }), high: odd === high,
      from: rest[0].text, to: rest[rest.length - 1].text, at: Object.fromEntries(odd.map(function (v) { return [v.i, true]; })) };
  }
  function middle(side) { var n = side.length; return n % 2 ? side[(n - 1) / 2].n : (side[n / 2 - 1].n + side[n / 2].n) / 2; }
  // Row numbers as a spreadsheet shows them, runs joined: "7 to 11", "4, 9 and 12 to 14", the first 10 runs at most.
  function rowWords(table, indices) {
    var nums = indices.map(function (i) { return lineOf(table, i); }), runs = [];
    nums.forEach(function (n) {
      var last = runs[runs.length - 1];
      if (last && n === last[1] + 1) last[1] = n; else runs.push([n, n]);
    });
    var words = runs.slice(0, 10).map(function (r) { return r[0] === r[1] ? String(r[0]) : r[0] + " to " + r[1]; });
    if (runs.length > 10) words.push(count(runs.length - 10, "other run", "other runs"));
    return words.length > 1 ? words.slice(0, -1).join(", ") + " and " + words[words.length - 1] : words[0];
  }
  function otherUnit(u) { return u === "kg" ? "lb" : u === "lb" ? "kg" : ""; }
  function noOther(u) { return !!u && !otherUnit(u); } // stones: about 2.2 apart is kg and lb, never stones and either

  // A weight in stones written with a decimal and nothing beside it: said as it is read, since 12.4 is also how some
  // people write 12 stones 4 pounds. A cell whose row has pounds of its own (weight_lb) is not one. "" with none.
  function stonesDecimal(entry, col) {
    if (entry.fields[col] !== "weight" || unitAt(entry, "weight_unit", col) !== "st") return "";
    var beside = entry.fields.indexOf("weight_lb"), said = "";
    entry.table.rows.some(function (r) {
      var m = /^(\d+)\.(\d+)$/.exec(plainCell(entry, r, col));
      if (!m || !+m[2] || (beside >= 0 && String(r[beside] == null ? "" : r[beside]).trim())) return false;
      said = labelOf(entry.table, col) + ": " + m[0] + " is read as " + m[0] + " stones, not " + count(+m[1], "stone", "stones") + " " + count(+m[2], "pound", "pounds") + ".";
      return true;
    });
    return said;
  }

  // ---------------------------------------------------------------- a file whose rows are wider than its names (G1)
  // Column alignment is judged for the whole file, never a row at a time: when rows hold more cells than the column
  // names (the first row's cells, in a file with no header row) and any of them holds a value past the names, a stray
  // delimiter or a comma not in quotes may have moved that row's values one column on, and every wide row is suspect.
  // The page says so beside the file, with the count and one line of it, and offers to read the file at its row
  // width: as many columns as its widest row, those past the names named by their place. By default the file is read
  // as before (a row with a value past the names left out, the other wide rows read with their empty cells past the
  // names dropped), and the warning says that too: nothing is cut unsaid. Null when no wide row holds a value.
  function widthOf(table) {
    if (table.width !== undefined) return table.width;
    var named = table.headers.slice(), h = named.length, widest = h, wide = 0, valued = 0, first = -1;
    table.rows.forEach(function (r, i) {
      if (r.length <= h) return;
      wide++;
      if (r.length > widest) widest = r.length;
      for (var c = h; c < r.length; c++) {
        if (String(r[c]).trim() !== "") { valued++; if (first < 0) first = i; break; }
      }
    });
    if (!valued) { table.width = null; return null; }
    var shorter = table.rows.filter(function (r) { return r.length >= h && r.length < widest; }).length, extra = [];
    for (var c = h; c < widest; c++) extra.push("Column " + (c + 1));
    table.width = { named: named, headers: named.concat(extra), wide: wide, valued: valued, widest: widest, shorter: shorter,
      line: lineOf(table, first), text: table.rows[first].join(table.delimiter || ",").slice(0, 160) };
    return table.width;
  }
  function widthWords(entry) {
    var w = entry.table.width, h = w.named.length, names = entry.table.headerless ? "the " + count(h, "cell", "cells") + " of its first row" : "its " + count(h, "column name", "column names");
    var first = count(w.wide, "row holds", "rows hold") + " more cells than " + names + (w.valued < w.wide ? ", " + count(w.valued, "of them with a value", "of them with values") + " past them" : ", with values past them") +
      ": a stray delimiter or a comma outside quotes may have moved values one column on. Line " + w.line + " reads: " + w.text + ".";
    if (!entry.atWidth) {
      return first + " As read now, " + count(w.valued, "row with a value past the names is", "rows with values past the names are") + " left out" +
        (w.valued < w.wide ? ", and the other " + count(w.wide - w.valued, "wide row is read by the names, its", "wide rows are read by the names, their") + " empty cells past them dropped" : "") +
        ". Check the first values beside each column below, or read the file at its row width.";
    }
    return first + " Read at its row width: " + count(w.widest, "column", "columns") + (w.widest - h === 1 ? ", the one" : ", the " + (w.widest - h).toLocaleString("en-GB")) + " past the names named by their place" +
      (w.shorter ? ", and " + count(w.shorter, "row shorter than that is", "rows shorter than that are") + " read with " + (w.shorter === 1 ? "its" : "their") + " last cells empty" : "") +
      ". The names may sit one column off from the values: check the first values beside each column below.";
  }
  // The person's choice: the file read by its names (as at first), or at its row width. The file's entry is made again
  // for its columns, as a file picked afresh is: a saved mapping of those columns, its shape, or the first guess.
  function readAtWidth(index, on) {
    var old = state.entries[index], table = old.table, w = table.width;
    table.headers = (on ? w.headers : w.named).slice();
    if (table.headerless) table.signature = table.headers.map(function (h, c) { return h + ": " + valueKind(table.rows, c); });
    var fresh = entryOf(table);
    fresh.atWidth = on; fresh.remember = old.remember; fresh.showUnused = old.showUnused;
    state.entries[index] = fresh;
    namesFrom(fresh, state.remembered, state.conflicts);
    ["lift", "cardio"].forEach(function (list) {
      Object.keys(state.remembered[list]).forEach(function (n) { if (state.names[list][n] === undefined) state.names[list][n] = state.remembered[list][n]; });
    });
    rerender();
  }

  // The names the person chose when they last sent a file of these columns (its saved mapping): offered again, to be
  // confirmed again. A saved choice never hides a name Spotter now holds exactly as the file writes it (rule 8): that
  // name is shown in the names step with the old choice beside it (conflicts), and its exact exercise is filled in.
  function namesFrom(e, remembered, conflicts) {
    var names = e.saved && e.saved.names;
    if (!names || typeof names !== "object") return;
    ["lift", "cardio"].forEach(function (list) {
      var mine = own(names, list);
      if (!mine || typeof mine !== "object") return;
      Object.keys(mine).forEach(function (name) {
        var v = mine[name];
        if (typeof v !== "string" || !(v === LEFT || spotter.lists[list].indexOf(v) >= 0)) return;
        if (readName(name, list).how === "exact") { if (v !== name) conflicts[list][name] = v; return; }
        remembered[list][name] = v;
      });
    });
  }

  function prepare(found) {
    var entries = found.tables.map(function (table) { widthOf(table); return entryOf(table); });
    var source = null, apps = entries.filter(function (e) { return e.shape; }).map(function (e) { return e.shape.source; });
    if (apps.length && apps.every(function (a) { return a === apps[0]; })) source = apps[0];
    var remembered = { lift: Object.create(null), cardio: Object.create(null) };
    var conflicts = { lift: Object.create(null), cardio: Object.create(null) };
    entries.forEach(function (e) { namesFrom(e, remembered, conflicts); });
    var chosen = { lift: Object.create(null), cardio: Object.create(null) };
    ["lift", "cardio"].forEach(function (list) { Object.keys(remembered[list]).forEach(function (n) { chosen[list][n] = remembered[list][n]; }); });
    var ownFile = ownFileOf(entries);
    state = { entries: entries, split: {}, names: chosen, remembered: remembered, conflicts: conflicts, meals: Object.create(null), source: source,
      notImported: found.notImported || [], passed: found.passed || [], pasted: !!found.pasted,
      manifest: !found.pasted && (found.formatVersion || 0) > 0, // a Spotter archive whose manifest.csv was read
      ownFile: ownFile.exercises, aliasFile: ownFile.aliases, aliasDropped: ownFile.dropped, aliasChoice: Object.create(null),
      own: { lift: Object.create(null), cardio: Object.create(null) },
      picked: { lift: Object.create(null), cardio: Object.create(null) } }; // the names the person chose on this page
    render();
  }

  // The field a shape gives each column, the first of two with one name, or "skip".
  function shapeFields(table, shape) {
    var taken = Object.create(null);
    return table.headers.map(function (header) {
      var h = norm(header), f = own(shape.fields || {}, h);
      if (!f || taken[h]) return "skip";
      taken[h] = true;
      return f;
    });
  }
  // A mapping of a known shape, saved before the page read details (its options hold no mark of them): each column the
  // shape now reads as a detail, and that mapping left out, kept as a note or read for its date alone, takes the shape's
  // field. A column the person gave another field keeps it, and a mapping saved since is used as it is.
  function withDetails(fields, shaped, options) {
    if (options.details) return fields;
    return fields.map(function (f, col) { return isDetail(shaped[col]) && ["skip", "keep_note", "date"].indexOf(f) >= 0 ? shaped[col] : f; });
  }

  // The columns of a file whose cells were kept in the note before the page read them as details (noteBefore): those its
  // shape names (noted), and those its saved mapping has, or had when it was first read, as a note.
  function notedCols(table, shape, memo) {
    var out = Object.create(null);
    ((shape && shape.noted) || []).forEach(function (name) { var c = table.headers.map(norm).indexOf(name); if (c >= 0) out[c] = "shape"; });
    if (!memo) return out;
    String((memo.options && memo.options.noted) || "").split("_").forEach(function (c) { if (c !== "") out[c] = out[c] || "saved"; });
    memo.fields.forEach(function (f, c) { if (f === "keep_note") out[c] = out[c] || "saved"; });
    return out;
  }
  // Saved with the mapping, so that the file read a third time is known as well: those that no shape names, by their places.
  function notedSaved(e) {
    return Object.keys(e.noted).filter(function (c) { return e.noted[c] === "saved" && isDetail(e.fields[c]); }).join("_").slice(0, 32);
  }

  // A file's entry on the page: its kind, each column's field, its dates' format and zone, its options, units and
  // what is asked; from a saved mapping of its columns, its shape, or the first guess.
  function entryOf(table) {
      var shape = table.shape, memo = savedFor(table), kind, fields, format, zone, options = {}, asks = [], notImported = null;
      var savedUnits = null, suggested = false, words = false;
      if (memo && !(shape && memo.shape !== shape.id) && !memoFits(memo, table)) memo = null;
      if (memo && table.headerless) {
        // A file with no header row is matched by its columns' places and kinds only: the saved fields are offered,
        // for the person to check; its dates' format and its units are read from this file again (rule 7).
        kind = memo.kind || "body"; fields = memo.fields.slice(); suggested = true;
        format = guessFormat(columnValues(table, dateColOf(fields))); zone = memo.zone || "local";
        Object.keys(memo.options || {}).forEach(function (k) { options[k] = memo.options[k]; });
      } else if (memo && (!shape || memo.shape === shape.id)) {
        kind = memo.kind || "body"; fields = memo.fields.slice(); format = memo.date_format === undefined ? "iso" : memo.date_format; zone = memo.zone || "local";
        // the saved options are copied: a change on the page never changes the mapping it started from
        Object.keys(memo.options || {}).forEach(function (k) { options[k] = memo.options[k]; });
        savedUnits = memo.units && typeof memo.units === "object" ? memo.units : null;
        if (shape && kind === shape.kind) fields = withDetails(fields, shapeFields(table, shape), options);
      } else if (shape) {
        kind = shape.kind;
        fields = shapeFields(table, shape);
        format = shape.format || guessFormat(columnValues(table, dateColOf(fields)));
        zone = shape.zone || "local";
        Object.keys(shape.options || {}).forEach(function (k) { options[k] = shape.options[k]; });
      } else {
        var guess = guessFields(table);
        kind = guess.kind; fields = guess.fields; asks = guess.asks; words = guess.translated;
        if (kind === "none") {
          notImported = guess.sets ? "Not imported: the rows of " + table.name + " look like sets of exercises, under column names the page does not know. Choose what its rows are, then what each column is, to import it" :
            "Not imported: no column of " + table.name + " reads as a Spotter field. Choose what its rows are to import it";
          kind = "none";
        }
        if (fields.indexOf("warmup") >= 0) options.warmups = true;
        format = guessFormat(columnValues(table, dateColOf(fields)));
        zone = "local";
      }
      if (shape && shapeFields(table, shape).some(isDetail)) options.details = true; // saved with the mapping (withDetails)
      var used = memo && (!shape || memo.shape === shape.id) ? memo : null;
      var entry = { table: table, shape: shape, kind: kind, fields: fields, format: format, zone: zone, options: options, memo: !!used, saved: used, noted: notedCols(table, shape, used),
        suggested: suggested, confirmed: !suggested, remember: true, savedUnits: savedUnits, chosen: Object.create(null), colUnits: Object.create(null),
        asks: asks, notImported: notImported, guessedNone: kind === "none" && !!notImported,
        // words: guessed from names in another language, sent once the person ticks wordsOk. numbers: the person's
        // answer to the file's one question about a comma or a dot. jumpChoice: theirs for rows that look like another
        // unit, by column.
        words: words, wordsOk: false, numbers: "", jumpChoice: Object.create(null) };
      if (shape && shape.weights) entry.logged = true; // weight_metadata.csv: used unless the person says not
      fileUnits(entry);
      return entry;
  }

  function columnValues(table, col) { // the date column's values the format is guessed from
    if (col < 0) return [];
    return table.rows.map(function (r) { return r[col] || ""; });
  }

  function optionList(select, values, words, chosen) {
    values.forEach(function (v) { select.appendChild(el("option", { value: v, text: words[v] || v, selected: v === chosen })); });
    return select;
  }

  function render() {
    mapCard.textContent = "";
    mapCard.hidden = false;
    mapCard.appendChild(el("h2", { id: "map-title", text: "Say what each column is" }));
    mapCard.appendChild(el("p", { class: "small", text: "Only the columns you give a Spotter field are sent, and only as rows. Of a column left out, no value ever leaves this device: only its name is sent, so that Spotter knows these columns again." }));
    state.notImported.forEach(function (x) { mapCard.appendChild(el("p", { class: "warn-line", text: "Not imported: " + x.why })); });
    if (state.passed.length) {
      var shown = state.passed.slice(0, 3).join(", ") + (state.passed.length > 3 ? " and others" : "");
      mapCard.appendChild(el("p", { class: "small", text: "Passed over " + count(state.passed.length, "file", "files") + " the page does not read: " + shown + "." }));
    }
    state.entries.forEach(function (entry, index) { mapCard.appendChild(fileSection(entry, index)); });
    mapCard.appendChild(unitsSection());
    var built = build();
    var names = namesSection(built.found, built.tooMany);
    if (names) mapCard.appendChild(names);
    var unsaved = namesUnsaved(built.entryNames);
    if (unsaved) built.notes.push(unsaved);
    if (built.notes.length) mapCard.appendChild(el("section", { class: "map-notes" }, built.notes.map(function (n) { return el("p", { class: "small", text: n }); })));
    var meals = mealsSection();
    if (meals) mapCard.appendChild(meals);
    var go = el("button", { class: "primary", type: "button", id: "import-go", text: "Preview the import" });
    go.addEventListener("click", function () { preview(); });
    mapCard.appendChild(el("p", { class: "error", id: "import-map-problem", role: "alert", hidden: true }));
    mapCard.appendChild(el("div", { class: "form-actions" }, [go]));
  }

  // Drawn again after every choice that changes the rows (a field, a kind, a format, a unit, an option, a name, a
  // meal): the names step, the notes and the units follow, and keyboard focus goes back to the control the person
  // changed.
  function rerender() {
    var y = window.scrollY, active = document.activeElement, id = active && active.id && mapCard.contains(active) ? active.id : "";
    render();
    window.scrollTo(0, y);
    var again = id ? document.getElementById(id) : null;
    if (again) again.focus({ preventScroll: true });
  }

  function fileSection(entry, index) {
    var table = entry.table, shape = entry.shape;
    var head = el("h3", { text: table.name + " " });
    var tag = shape ? (shape.verified ? shape.app + ": recognised" : shape.app + ": recognised, check the columns") :
      entry.suggested ? "A saved mapping to check" : (entry.memo ? "Your saved mapping" : "Not recognised: say what each column is");
    head.appendChild(el("span", { class: "tag" + (shape && !shape.verified ? " tag-behind" : ""), text: tag }));
    var box = el("section", { class: "map-file", "data-file": String(index) }, [head,
      el("p", { class: "small", text: count(table.rows.length, "row", "rows") + ", " + count(table.headers.length, "column", "columns") + "." })]);
    if (table.encoding && table.encoding !== "UTF-8") {
      box.appendChild(el("p", { class: "small", text: "Read as " + table.encoding + " text, not UTF-8. Check that the names and words below look right." }));
    }
    if (table.above && table.above.length) {
      box.appendChild(el("p", { class: "small", text: "Passed over " + count(table.above.length, "line", "lines") + " above the column names: " + table.above.join(", ") + "." }));
    }
    if (table.repeats) box.appendChild(el("p", { class: "small", text: "The column names come again inside the file " + count(table.repeats, "time", "times") + ": each such line is left out." }));
    if (entry.memo && !entry.suggested) box.appendChild(el("p", { class: "small", text: "Using the mapping you saved for these columns." }));
    if (shape && shape.ask) box.appendChild(el("p", { class: "warn-line", text: shape.ask }));
    if (shape && shape.own) {
      var ownCount = Object.keys(state.ownFile.lift).length + Object.keys(state.ownFile.cardio).length;
      box.appendChild(el("p", { text: shape.reason + ": " + count(ownCount, "exercise", "exercises") + " and " +
        count(state.aliasFile.length, "name", "names") + (ownCount + state.aliasFile.length ? ", each offered under Exercise names below." : ".") }));
      if (state.aliasDropped) box.appendChild(el("p", { class: "warn-line", text: count(state.aliasDropped, "line of it is", "lines of it are") + " not an exercise or a name this page can keep: left out." }));
      var worksAt = table.headers.map(norm).indexOf("primary_muscles"); // the export has them, and they are not read back
      if (table.rows.some(function (r) { return worksAt >= 0 && r[worksAt]; })) box.appendChild(el("p", { text: shape.unread + "." }));
      return box;
    }
    if (shape && shape.kind === "none") {
      if (shape.weights) {
        // used with bodyweight.csv, and said so: the person may turn it off, and then nothing of it is sent
        box.appendChild(el("p", { text: (entry.logged ? shape.said : shape.unused) + "." }));
        var logged = el("input", { type: "checkbox", id: "logged-" + index, checked: entry.logged });
        logged.addEventListener("change", function () { entry.logged = logged.checked; rerender(); });
        box.appendChild(el("label", { class: "choice", for: "logged-" + index }, [logged, el("span", { text: "Use the number and unit each weigh-in was logged with" })]));
        return box;
      }
      box.appendChild(el("p", { text: (shape.said && !(shape.beside && !besideUsed(entry)) ? shape.said : "Left out: " + shape.reason) + "." }));
      return box;
    }
    if (table.headerless) box.appendChild(el("p", { class: "warn-line", text: "This file has no header row: its first line is read as a row, and its columns are named by their place. Say what each column is." }));
    if (entry.suggested) {
      box.appendChild(el("p", { class: "warn-line", text: "These columns are filled in from a mapping you saved for another file with no header row and columns of the same kinds. Its dates and units are read from this file again. Check each column, then tick below." }));
      var sure = el("input", { type: "checkbox", id: "confirm-" + index, checked: entry.confirmed });
      sure.addEventListener("change", function () { entry.confirmed = sure.checked; });
      box.appendChild(el("label", { class: "choice", for: "confirm-" + index }, [sure, el("span", { text: "These columns are right for this file" })]));
    }
    if (entry.words && entry.kind !== "none") {
      box.appendChild(el("p", { class: "warn-line", text: "Some columns were guessed from their names in another language. Check each one, then tick below." }));
      var wordsOk = el("input", { type: "checkbox", id: "words-" + index, checked: entry.wordsOk });
      wordsOk.addEventListener("change", function () { entry.wordsOk = wordsOk.checked; });
      box.appendChild(el("label", { class: "choice", for: "words-" + index }, [wordsOk, el("span", { text: "These columns are right for this file" })]));
    }
    var kindId = "kind-" + index;
    var kind = optionList(el("select", { id: kindId }), ["body", "lift", "food", "cardio", "none"], KIND_WORDS, entry.kind);
    kind.addEventListener("change", function () {
      entry.kind = kind.value;
      entry.guessedNone = false;
      entry.chosen = Object.create(null);
      if (entry.kind !== "none") {
        var guess = guessFields(table, entry.kind);
        entry.fields = guess.fields; entry.asks = guess.asks; entry.words = guess.translated;
        entry.options.warmups = entry.fields.indexOf("warmup") >= 0 ? true : entry.options.warmups;
        fileUnits(entry);
      }
      rerender();
    });
    box.appendChild(el("div", { class: "field" }, [el("label", { for: kindId, text: "Each row is" }), kind]));
    if (entry.kind === "none") {
      if (entry.guessedNone) box.appendChild(el("p", { class: "warn-line", text: entry.notImported + "." }));
      return box;
    }
    if (table.width) { // rows wider than the names, some with values past them (G1): said, and the person chooses
      var widthId = "width-" + index, w = table.width;
      var pickWidth = el("select", { id: widthId }, [
        el("option", { value: "names", text: "By its " + count(w.named.length, table.headerless ? "column of the first row" : "column name", table.headerless ? "columns of the first row" : "column names") + ", as at first", selected: !entry.atWidth }),
        el("option", { value: "width", text: "At its row width, " + count(w.widest, "column", "columns"), selected: !!entry.atWidth })]);
      pickWidth.addEventListener("change", function () { readAtWidth(index, pickWidth.value === "width"); });
      box.appendChild(el("p", { class: "warn-line", id: "width-note-" + index, text: widthWords(entry) }));
      box.appendChild(el("div", { class: "field" }, [el("label", { for: widthId, text: "Read this file" }), pickWidth]));
    }
    var formatId = "format-" + index, zoneId = "zone-" + index;
    var format = el("select", { id: formatId });
    if (!entry.format) format.appendChild(el("option", { value: "", text: "Choose", selected: true }));
    optionList(format, Object.keys(FORMATS), FORMATS, entry.format);
    format.addEventListener("change", function () { entry.format = format.value; rerender(); });
    var zone = optionList(el("select", { id: zoneId }), ["local", "utc"], { local: "As written: my own time", utc: "UTC: moved to my time zone" }, entry.zone);
    zone.addEventListener("change", function () { entry.zone = zone.value; rerender(); });
    box.appendChild(el("div", { class: "field-row" }, [
      el("div", { class: "field" }, [el("label", { for: formatId, text: "Dates are written like" }), format]),
      el("div", { class: "field" }, [el("label", { for: zoneId, text: "Times in the file are" }), zone])]));
    var dateCol = dateColOf(entry.fields);
    if (dateCol >= 0 && !entry.format) {
      box.appendChild(el("p", { class: "warn-line", text: "These dates could be day first (29/04) or month first (04/29), and they give other days each way. Choose how they are written." }));
    } else if (dateCol >= 0) {
      var bad = table.rows.slice(0, 200).filter(function (r) { return String(r[dateCol] || "").trim() && !totalsRow(r) && parseDate(r[dateCol], entry.format, entry.zone) === null; }).length;
      if (bad) box.appendChild(el("p", { class: "warn-line", text: bad + " of the first rows' dates do not read in that format: choose another." }));
      if (/2$/.test(entry.format)) {
        box.appendChild(el("p", { class: "small", text: "The years are written with 2 digits: each is read as 20 and those digits, so 26 is 2026." }));
        var later = table.rows.filter(function (r) { var d = parseDate(r[dateCol], entry.format, "utc"); return !!d && +d.slice(0, 4) > thisYear(); }).length;
        if (later) box.appendChild(el("p", { class: "warn-line", text: count(later, "row's year reads", "rows' years read") + " past this year, so 19 could be meant: " + (later === 1 ? "it is" : "they are") + " left out. Write the years in full to bring " + (later === 1 ? "it" : "them") + " in." }));
      }
    }
    (entry.asks || []).forEach(function (a) { if (entry.fields[a.col] === "skip") box.appendChild(el("p", { class: "warn-line", text: a.text })); });
    // a field given to two columns, or a column whose name says a unit its field does not take: said here, and
    // Preview refuses until it is put right (rules 2 and 4)
    mappingTroubles(entry).forEach(function (t) { box.appendChild(el("p", { class: "warn-line", text: t })); });
    if (entry.fields.indexOf("session") < 0 && entry.shape && entry.shape.joined) {
      box.appendChild(el("p", { class: "warn-line", text: "session_id is left out: each set's date comes from its session, so every set of this file is left out." }));
    }
    (entry.mixed || []).forEach(function (m) {
      if (!groupOf(entry.fields[m.col])) return;
      box.appendChild(el("p", { class: "warn-line", text: labelOf(table, m.col) + " holds numbers in more than one unit: " +
        m.counts.map(function (c) { return count(c[1], "row", "rows") + " in " + unitText(groupOf(entry.fields[m.col]), c[0]); }).join(", ") + ". Each is read in the unit written beside it. Check them." }));
    });
    entry.fields.forEach(function (f, col) {
      var said = stonesDecimal(entry, col);
      if (said) box.appendChild(el("p", { class: "warn-line", text: said }));
    });
    // the file's one question about a comma or a dot inside its numbers, with a number from the file (rule 1)
    var asked = numberAsk(entry);
    if (asked) {
      var numbersId = "numbers-" + index, ex = asked.reading.example, mark = asked.reading.mark === "comma" ? "comma" : "dot";
      var numbers = el("select", { id: numbersId }, [el("option", { value: "", text: "Choose", selected: !entry.numbers }),
        el("option", { value: "thousands", text: groupedValue(ex) + ": the " + mark + " is between thousands", selected: entry.numbers === "thousands" }),
        el("option", { value: "decimal", text: pointValue(ex) + ": the " + mark + " is the decimal point", selected: entry.numbers === "decimal" })]);
      numbers.addEventListener("change", function () { entry.numbers = numbers.value; fileUnits(entry); rerender(); });
      box.appendChild(el("p", { class: "warn-line", text: numberQuestion(entry, asked) }));
      box.appendChild(el("div", { class: "field" }, [el("label", { for: numbersId, text: "In this file, " + ex + " is" }), numbers]));
    }
    // rows of a weigh-in column that look like another unit: named, and the person chooses before Preview (rule 1)
    Object.keys(entry.jumps || {}).forEach(function (key) {
      var col = +key, jump = entry.jumps[col], u = unitAt(entry, "weight_unit", col), other = otherUnit(u), id = "jump-" + index + "-" + col;
      var rowsSaid = rowWords(table, jump.rows), shownTexts = jump.texts.slice(0, 10).join(", ") + (jump.texts.length > 10 ? " and " + count(jump.texts.length - 10, "more", "more") : "");
      box.appendChild(el("p", { class: "warn-line", text: labelOf(table, col) + ": " + (jump.rows.length === 1 ? "row " : "rows ") + rowsSaid + " look like another unit: " +
        shownTexts + ". The other rows run from " + jump.from + " to " + jump.to + "." + (other ? " If those are in " + u + ", these may be in " + other + "." : "") }));
      var pickJump = el("select", { id: id }, [el("option", { value: "", text: "Choose", selected: !entry.jumpChoice[col] }),
        el("option", { value: "same", text: u ? unitText("weight_unit", u) + ", as the other rows" : "The same unit as the other rows", selected: entry.jumpChoice[col] === "same" }),
        noOther(u) ? null : el("option", { value: "other", text: other ? other + ", the other unit" : "The other unit", selected: entry.jumpChoice[col] === "other" }),
        el("option", { value: "out", text: "Leave them out", selected: entry.jumpChoice[col] === "out" })]);
      pickJump.addEventListener("change", function () { entry.jumpChoice[col] = pickJump.value; rerender(); });
      box.appendChild(el("div", { class: "field" }, [el("label", { for: id, text: (jump.rows.length === 1 ? "Row " : "Rows ") + rowsSaid + " are in" }), pickJump]));
    });
    var ranges = rangesIn(entry);
    if (ranges) {
      var rangeId = "ranges-" + index;
      var pickRange = optionList(el("select", { id: rangeId }), ["out", "low", "high"],
        { out: "Leave those rows out", low: "Take the lower number", high: "Take the higher number" }, entry.options.ranges || "out");
      pickRange.addEventListener("change", function () { entry.options.ranges = pickRange.value; rerender(); });
      // (the rows a range makes change with it: drawn again, as every other choice is)
      box.appendChild(el("div", { class: "field" }, [el("label", { for: rangeId, text: count(ranges, "row writes", "rows write") + " a range, such as 8-10, where one number goes" }), pickRange]));
    }
    // A wide file (more than 5 columns left out): the columns left out are hidden behind one button, hidden at first at
    // phone width, so the mapped ones stay in view. The rows keep the file's order. The person's choice to show or
    // hide them stays while the page is drawn again.
    var unused = table.headers.map(function (_, col) { return col; }).filter(function (col) { return entry.fields[col] === "skip"; });
    var fold = unused.length > 5;
    var open = !fold || (entry.showUnused !== undefined ? entry.showUnused : !window.matchMedia("(max-width: 719.98px)").matches);
    var rows = el("tbody");
    table.headers.forEach(function (header, col) {
      var id = "field-" + index + "-" + col;
      var choices = ["skip", "date", "time"].concat(FIELDS[entry.kind] || []).concat(["source_id", "deleted"]).concat(spotterCardio(entry) ? SPOTTER_ESTIMATE : [])
        .concat(spotterFood(entry) ? SPOTTER_FOOD : []).concat(spotterNoted(entry) ? ["notes"] : []).concat(entry.shape && entry.shape.joined ? ["session"] : []);
      var select = optionList(el("select", { id: id }), choices, FIELD_WORDS, entry.fields[col]);
      select.addEventListener("change", function () {
        entry.fields[col] = select.value;
        Object.keys(entry.chosen).forEach(function (k) { if (k.split(":")[1] === String(col)) delete entry.chosen[k]; }); // a new field: its unit read again
        if (select.value === "warmup" && entry.options.warmups === undefined) entry.options.warmups = true;
        fileUnits(entry);
        rerender();
      });
      rows.appendChild(el("tr", { hidden: !open && entry.fields[col] === "skip" }, [
        el("th", { scope: "row", class: "name" }, [el("label", { for: id, text: labelOf(table, col) })]),
        el("td", { class: "remark", text: examplesOf(table, col).join(" · ") || "(empty)" }),
        el("td", {}, [select])]));
    });
    var tableId = "columns-" + index;
    if (fold) {
      var toggle = el("button", { type: "button", class: "secondary map-unused", id: "unused-" + index, "aria-expanded": open ? "true" : "false", "aria-controls": tableId,
        text: (open ? "Hide the " : "Show the ") + count(unused.length, "column", "columns") + " left out" });
      toggle.addEventListener("click", function () { entry.showUnused = !open; rerender(); });
      box.appendChild(el("p", {}, [toggle]));
    }
    box.appendChild(el("div", { class: "table-wrap" }, [el("table", { class: "map-columns map-stack", id: tableId }, [
      el("thead", {}, [el("tr", {}, [el("th", { scope: "col", text: "Column" }), el("th", { scope: "col", text: "First values" }), el("th", { scope: "col", text: "Spotter field" })])]),
      rows])]));
    if (entry.fields.indexOf("notes") >= 0 || entry.fields.indexOf("keep_note") >= 0) {
      box.appendChild(el("p", { class: "small", text: "Your assistant sees a note with its entry." }));
    }
    if (entry.options.warmups !== undefined) box.appendChild(option(entry, "warmups", "Leave out warm-up sets"));
    if (entry.options.adjustment !== undefined) box.appendChild(option(entry, "adjustment", "Leave out the app's calorie adjustment rows: they are not exercise"));
    if (entry.options.totals !== undefined) box.appendChild(el("p", { class: "small", text: "Each day's Total row is left out: it is the sum of the day's groups, and would count them twice." }));
    var remember = el("input", { type: "checkbox", id: "remember-" + index, checked: entry.remember });
    remember.addEventListener("change", function () { entry.remember = remember.checked; });
    box.appendChild(el("label", { class: "choice", for: "remember-" + index }, [remember, el("span", { text: "Remember this mapping for files with these columns" })]));
    return box;
  }

  function option(entry, name, words) {
    var id = "option-" + name + "-" + state.entries.indexOf(entry);
    var box = el("input", { type: "checkbox", id: id, checked: entry.options[name] });
    box.addEventListener("change", function () { entry.options[name] = box.checked; rerender(); }); // the rows change with it
    return el("label", { class: "choice", for: id }, [box, el("span", { text: words })]);
  }

  // What is wrong with a file's mapping, in the person's words: a field given to more than one column, a column whose
  // name says a unit its field does not take. Preview refuses while any is left.
  var MANY_ALLOWED = { skip: true, keep_note: true, unit: true };
  function mappingTroubles(entry) {
    if (entry.kind === "none" || (entry.shape && entry.shape.kind === "none")) return [];
    var out = [], cols = Object.create(null), table = entry.table;
    entry.fields.forEach(function (f, col) {
      if (MANY_ALLOWED[f]) return;
      (cols[f] = cols[f] || []).push(col);
      if (!table.headerless) {
        var trouble = unitTrouble(table.headers[col], f);
        if (trouble && trouble.kind === "refuse") out.push(trouble.text);
      }
    });
    Object.keys(cols).forEach(function (f) {
      if (cols[f].length < 2) return;
      out.push(FIELD_WORDS[f] + " is given to " + cols[f].length + " columns of " + table.name + ": " +
        cols[f].map(function (c) { return labelOf(table, c); }).join(" and ") + ". Give it to one, and leave the others out.");
    });
    if (cols.weight_lb && (!cols.weight || unitAt(entry, "weight_unit", cols.weight[0]) !== "st")) {
      out.push("Pounds beside stones needs a weight column in stones. Choose stones for the weight, or leave the pounds out.");
    }
    Object.keys(entry.readings || {}).forEach(function (col) {
      var r = entry.readings[col];
      if (r.how === "mixed" && entry.fields[col] !== "skip") {
        out.push(labelOf(table, +col) + " writes numbers two ways, " + r.a + " and " + r.b + ", so the page cannot tell which mark is the decimal point. " +
          "Export the file again with one way of writing numbers, or leave the column out.");
      }
    });
    return out;
  }

  function allSlots() {
    var out = [];
    state.entries.forEach(function (e) { out = out.concat(slotsOf(e)); });
    return out;
  }
  // One choice of a group's unit covers every column of it while they agree; columns that differ (or one is not
  // known while another is) each get their own choice, and stay apart once they did.
  function splitGroup(group, slots) {
    if (slots.length > 1 && slots.some(function (s) { return unitAt(s.entry, group, s.col) !== unitAt(slots[0].entry, group, slots[0].col); })) state.split[group] = true;
    return !!state.split[group] && slots.length > 1;
  }
  // The unit a send names, by unit kind: the columns' own when they agree, else Spotter's own (kg, km, cm). A row
  // whose column's unit is not the send's sends its numbers as written, naming its own unit, and Spotter converts them
  // once (the owner's ruling, 2026-12-20). Metres, which no send names, are converted on the page into the send's
  // unit. A speed is sent in the send's distance unit an hour.
  function sendUnit(u) {
    var known = [];
    allSlots().forEach(function (s) {
      if (unitField(s.entry.fields[s.col]) !== u && !(s.entry.fields[s.col] === "metric" && s.group === u)) return;
      var v = unitAt(s.entry, s.group, s.col);
      if (v) known.push(sentUnit(u, v)); // metres are turned into km on the page
    });
    if (!known.length) return "";
    return known.every(function (x) { return x === known[0]; }) ? known[0] : BASE[u];
  }

  var GROUP_LABELS = { weight_unit: "Weights are in", distance_unit: "Distances are in", speed: "Speeds are in", length_unit: "Body sizes are in" };
  function unitsSection() {
    var parts = [], split = false, many = state.entries.length > 1;
    function unitSelect(id, group, value, label, slots) {
      var select = el("select", { id: id }, [el("option", { value: "", text: "Choose", selected: !value })]);
      GROUP_UNITS[group].forEach(function (v) { select.appendChild(el("option", { value: v, text: unitText(group, v), selected: value === v })); });
      select.addEventListener("change", function () {
        slots.forEach(function (s) { s.entry.chosen[slotKey(group, s.col)] = select.value; fileUnits(s.entry); });
        rerender(); // the rows follow the unit
      });
      return el("div", { class: "field" }, [el("label", { for: id, text: label }), select]);
    }
    Object.keys(GROUP_LABELS).forEach(function (group) {
      var slots = allSlots().filter(function (s) { return s.group === group; });
      if (!slots.length) return;
      if (!splitGroup(group, slots)) { parts.push(unitSelect("unit-" + group, group, unitAt(slots[0].entry, group, slots[0].col), GROUP_LABELS[group], slots)); return; }
      split = true;
      slots.forEach(function (s) {
        var index = state.entries.indexOf(s.entry), column = labelOf(s.entry.table, s.col);
        parts.push(unitSelect("unit-" + group + "-" + index + "-" + s.col, group, unitAt(s.entry, group, s.col),
          (many ? s.entry.table.name + ", " : "") + column + (s.entry.fields[s.col] === "metric" ? ", " + GROUP_WORDS[group] : "") + " is in", [s]));
      });
    });
    if (!parts.length) return el("div");
    return el("section", { class: "map-units" }, [el("h3", { text: "Units" }),
      el("p", { class: "small", text: "A unit named in a column fills the choice for that column only: another column's numbers can be in another unit. Check them." }),
      split ? el("p", { class: "small", text: "These columns' units differ, so each has its own choice. Each number is sent as written, with the unit chosen for its column, and Spotter converts each number once." }) : null,
      el("div", { class: "field-row" }, parts)]);
  }

  // Whether a row's cells can be told apart as the file is read now: a row with values past the names, or with fewer
  // cells than they name, is left out (build), and no value of it is offered to choose for (a meal to place).
  function cellsFit(entry, raw) {
    var t = entry.table, named = entry.atWidth && t.width ? t.width.named.length : t.headers.length;
    if (raw.length > t.headers.length) return !raw.slice(t.headers.length).some(function (c) { return String(c).trim() !== ""; });
    return raw.length >= named;
  }

  function distinct(kinds, field) {
    var seen = Object.create(null), out = [];
    state.entries.forEach(function (e) {
      if (kinds.indexOf(e.kind) < 0 || (e.shape && e.shape.kind === "none")) return;
      var col = e.fields.indexOf(field);
      if (col < 0) return;
      e.table.rows.forEach(function (r) {
        if (!cellsFit(e, r)) return;
        var v = String(r[col] || "").trim();
        if (v && !seen[v] && out.length < LIMITS.names) { seen[v] = true; out.push(v); }
      });
    });
    return out;
  }

  // The person's choice for a file's name in a list: a Spotter name, OWN, LEFT, or "" (none yet). Until the person
  // chooses, what Spotter reads it as; a name not on the list, OWN when it can be kept, else the first closest name.
  // A name Spotter's list does not take is kept as the person's own exercise unless they choose (Stage 9).
  function chosenName(list, name) {
    var mine = state.names[list];
    if (mine[name] === undefined) mine[name] = ownable(list, name) ? OWN : readName(name, list).suggestion;
    return mine[name];
  }

  // What the names step says of a name: how Spotter reads it, then the choice as it stands (G6c). The words that ask
  // the person to choose, or to check what was filled in, are said only while that is so: once a choice is made, on
  // this page or when the file was last sent, they say the choice.
  function nameWords(list, name, r, keep, current) {
    var picked = !!state.picked[list][name];
    var now = current === OWN ? "Kept as your own exercise." : current === LEFT ? "Its rows are left out." : "You chose " + current + ".";
    if (r.how === "read") {
      var reads = "Spotter reads this as " + r.suggestion + ((spotter[list].own || []).indexOf(r.suggestion) >= 0 ? ", one of your own exercises." : ".");
      return current === r.suggestion ? reads : reads + " " + now;
    }
    if (r.how === "picked") {
      var picks = "Spotter picks " + r.suggestion + " for this word, as it does in chat. It could also be " + r.choices.filter(function (c) { return c !== r.suggestion; }).join(", ") + ".";
      return current === r.suggestion ? picks : picks + " " + now;
    }
    if (r.how === "ask") return "This word could be " + r.choices.join(", ") + (current ? ". " + now : ": choose one.");
    if (r.how === "closest") {
      var near = "Not on Spotter's list. Closest: " + r.choices.join(", ") + ".";
      if (keep && current === OWN) return near + " Kept as your own exercise unless you choose one of them.";
      if (!keep && current === r.suggestion && !picked) return near + " The first is filled in: check it.";
      return near + " " + now;
    }
    if (r.how === "none") {
      if (keep && current === OWN) return "Not on Spotter's list, and no name is close. Kept as your own exercise unless you choose another.";
      if (!current) return "Not on Spotter's list, and no name is close: choose one, or leave its rows out.";
      return "Not on Spotter's list, and no name is close. " + now;
    }
    var before = state.conflicts[list][r.suggestion]; // exact: Spotter now holds the name as written
    if (current === r.suggestion && !picked) return "Spotter now holds this name as written: " + r.suggestion + " is filled in. When you last sent this file you chose " + before + " for it: choose that again if it still holds.";
    return "Spotter now holds this name as written. When you last sent this file you chose " + before + " for it. " + now;
  }

  function nameSelect(id, list, name, info, keep) {
    var current = chosenName(list, name), select = el("select", { id: id });
    if (!current) select.appendChild(el("option", { value: "", text: "Choose", selected: true }));
    if (keep) select.appendChild(el("option", { value: OWN, text: "Keep as my own exercise", selected: current === OWN }));
    if (info.choices.length) {
      var near = el("optgroup", { label: info.how === "closest" ? (keep ? "It is this Spotter exercise: closest" : "Closest") : "Could be" });
      info.choices.forEach(function (c) { near.appendChild(el("option", { value: c, text: c, selected: c === current })); });
      select.appendChild(near);
    }
    select.appendChild(el("option", { value: LEFT, text: "Leave these rows out", selected: current === LEFT }));
    var mine = (spotter[list].own || []).filter(function (n) { return info.choices.indexOf(n) < 0; });
    if (mine.length) {
      var yours = el("optgroup", { label: "Your own exercises" });
      mine.forEach(function (n) { yours.appendChild(el("option", { value: n, text: n, selected: n === current })); });
      select.appendChild(yours);
    }
    var every = el("optgroup", { label: list === "lift" ? "Every Spotter lift" : "Every Spotter cardio activity" });
    spotter.lists[list].forEach(function (n) {
      if (info.choices.indexOf(n) < 0 && mine.indexOf(n) < 0) every.appendChild(el("option", { value: n, text: n, selected: n === current }));
    });
    select.appendChild(every);
    select.addEventListener("change", function () {
      state.names[list][name] = select.value;
      state.picked[list][name] = true;
      if (select.value === OWN) ownSetting(list, name).chosen = true;
      rerender(); // which rows are lift sets, and the notes, follow the name
      var again = document.getElementById(id);
      if (again) again.focus();
    });
    return select;
  }

  // Under a name kept as the person's own: what a lift of it records, and the Spotter exercise it is a kind of.
  function ownControls(id, list, name) {
    var o = ownSetting(list, name), parts = [];
    if (list === "lift") {
      var records = optionList(el("select", { id: id + "-records" }), Object.keys(RECORDS_WORDS), RECORDS_WORDS, ownRecords(name));
      records.addEventListener("change", function () { o.records = records.value; o.chosen = true; rerender(); });
      parts.push(el("div", { class: "field" }, [el("label", { for: id + "-records", text: "Each set records" }), records]));
    }
    var link = el("select", { id: id + "-link" }, [el("option", { value: "", text: "Nothing on Spotter's list", selected: !o.link })]);
    spotter.lists[list].forEach(function (n) { if (isShared(list, n)) link.appendChild(el("option", { value: n, text: n, selected: n === o.link })); });
    link.addEventListener("change", function () { o.link = link.value; });
    parts.push(el("div", { class: "field" }, [el("label", { for: id + "-link", text: "A kind of, optional" }), link]));
    return el("div", { class: "own-controls" }, parts);
  }

  // The names step lists each name of the rows Spotter does not hold as written, then a Spotter export's own
  // exercises no row names and its own names for exercises.
  function namesShown(found) {
    var shown = found.filter(function (f) { return readName(f.name, f.list).how !== "exact" || own(state.conflicts[f.list], f.name) !== null; });
    var seen = Object.create(null);
    found.forEach(function (f) { seen[f.list + "|" + f.name] = true; });
    ["lift", "cardio"].forEach(function (list) {
      Object.keys(state.ownFile[list]).forEach(function (name) {
        if (!seen[list + "|" + name] && readName(name, list).how !== "exact") shown.push({ list: list, name: name, rows: 0 });
      });
    });
    return shown;
  }

  function aliasTarget(a) { // where a Spotter export's own name now points: as its exercise's name was chosen
    if (!fromFile(a.list, a.target)) return a.target;
    var chosen = chosenName(a.list, a.target);
    return chosen === LEFT || chosen === "" ? null : sentName(a.list, a.target, chosen);
  }

  function tooManyWords() {
    return "These files name more than " + LIMITS.names + " exercises, more than the page lists at once. Split the file by date, or export a shorter period, and import each part.";
  }

  function namesSection(found, tooMany) {
    if (tooMany) { // bounded before anything is drawn (rule 5): no select of the names is made
      return el("section", { class: "map-names", id: "import-names-step" }, [el("h3", { text: "Exercise names" }),
        el("p", { class: "warn-line", text: tooManyWords() })]);
    }
    var shown = namesShown(found);
    // Each own name shown keeps its place in the file's list (k), so a choice is read back for the name it was made for.
    var aliases = state.aliasFile.map(function (a, k) { return { a: a, k: k }; })
      .filter(function (x) { return readName(x.a.words, x.a.list).how !== "exact"; });
    if (!shown.length && !aliases.length) return null;
    var rows = el("tbody");
    shown.forEach(function (f, k) {
      var info = readName(f.name, f.list), id = "name-" + k, noteId = "name-note-" + k, keep = ownable(f.list, f.name);
      var file = fromFile(f.list, f.name), current = chosenName(f.list, f.name);
      var memo = state.remembered[f.list][f.name] !== undefined && state.remembered[f.list][f.name] === state.names[f.list][f.name];
      var words = nameWords(f.list, f.name, info, keep, current);
      // set apart while a name still asks to be chosen or checked: never once the person chose, or chose to leave it out
      var look = current === "" || (!state.picked[f.list][f.name] && current !== OWN && current !== LEFT &&
        (info.how === "closest" || info.how === "none" || info.how === "ask" || info.how === "exact"));
      if (file) words = "One of your own exercises in the file" + (!file.hidden ? "" : hiddenKept(f.list, f.name) ? ", hidden there: it comes back hidden, as it was" : ", hidden there: it comes back shown") + ". " + words;
      if (memo) words = "Your choice when you last sent this file. " + words;
      var select = nameSelect(id, f.list, f.name, info, keep);
      select.setAttribute("aria-describedby", noteId);
      var rowsSaid = f.rows ? count(f.rows, "row", "rows") : "no rows";
      rows.appendChild(el("tr", { "data-name": f.name, "data-list": f.list }, [
        el("th", { scope: "row", class: "name" }, [el("label", { for: id, text: f.name }),
          el("span", { class: "small count", text: rowsSaid + (f.list === "cardio" ? ", cardio" : "") })]),
        el("td", { class: "remark" + (look ? " warn-line" : ""), id: noteId, text: words }),
        el("td", {}, [select, current === OWN ? ownControls(id, f.list, f.name) : null])]));
    });
    aliases.forEach(function (x) {
      var a = x.a, k = x.k;
      var id = "alias-" + k, target = aliasTarget(a), choice = state.aliasChoice[k] || (target ? "keep" : LEFT);
      var keepOption = el("option", { value: "keep", text: target ? "Keep as my name for " + target : "Its exercise is left out", selected: choice === "keep" });
      keepOption.disabled = !target;
      var select = el("select", { id: id }, [keepOption, el("option", { value: LEFT, text: "Leave this name out", selected: choice === LEFT })]);
      select.addEventListener("change", function () { state.aliasChoice[k] = select.value; });
      rows.appendChild(el("tr", { "data-name": a.words, "data-list": a.list, "data-alias": "1" }, [
        el("th", { scope: "row", class: "name" }, [el("label", { for: id, text: a.words }), el("span", { class: "small count", text: "your name, no rows" })]),
        el("td", { class: "remark", text: "Your own name for " + a.target + " in the file." }),
        el("td", {}, [select])]));
    });
    return el("section", { class: "map-names", id: "import-names-step" }, [el("h3", { text: "Exercise names" }),
      el("p", { class: "small", text: "Each name below is not on Spotter's list as the file writes it. Keep it as your own exercise, choose the Spotter exercise it is, or leave its rows out. Nothing is sent until you preview. Your own exercises are made when you preview, and a Spotter exercise you choose is kept as your name for it, for the next file and the chat. If you cancel the preview, or it ends, they are taken away again." }),
      el("div", { class: "table-wrap" }, [el("table", { class: "map-pairs map-stack" }, [el("thead", {}, [el("tr", {}, [el("th", { scope: "col", text: "In the file" }), el("th", { scope: "col", text: "What Spotter reads" }), el("th", { scope: "col", text: "In Spotter" })])]), rows])])]);
  }

  // What a send keeps besides its rows: the names kept as the person's own, and their own names for an exercise.
  function namesKept(found) {
    var own = [], aliases = [], seen = Object.create(null);
    namesShown(found).forEach(function (f) {
      var chosen = chosenName(f.list, f.name), how = readName(f.name, f.list).how;
      if (chosen === OWN) {
        var o = ownSetting(f.list, f.name);
        var item = { name: keptName(f.name), kind: f.list, records: f.list === "lift" ? ownRecords(f.name) : null, linked_to: o.link || null };
        if (hiddenKept(f.list, f.name)) item.hidden = true;
        own.push(item);
      } else if (chosen && chosen !== LEFT && (how === "closest" || how === "none") && keepable(f.name) && !seen[f.name]) {
        seen[f.name] = true; // pick 6: a name not on the list, chosen as a Spotter exercise, is kept as theirs for it
        aliases.push({ words: keptName(f.name), exercise: chosen });
      }
    });
    state.aliasFile.forEach(function (a, k) {
      var target = aliasTarget(a);
      if (target && (state.aliasChoice[k] || "keep") === "keep" && !seen[a.words] && readName(a.words, a.list).how !== "exact") {
        seen[a.words] = true;
        aliases.push({ words: keptName(a.words), exercise: target });
      }
    });
    return { own: own, aliases: aliases };
  }

  function mealsSection() {
    var meals = distinct(["food"], "meal").filter(function (m) { return !own(MEALS, norm(m)) && norm(m) !== "total"; });
    if (!meals.length) return null;
    var rows = el("tbody");
    meals.forEach(function (meal, k) {
      var id = "meal-" + k;
      var select = el("select", { id: id }, [el("option", { value: "", text: "Choose" })]);
      ["breakfast", "lunch", "dinner", "snack"].forEach(function (v) { select.appendChild(el("option", { value: v, text: v, selected: state.meals[meal] === v })); });
      select.addEventListener("change", function () { state.meals[meal] = select.value; rerender(); });
      rows.appendChild(el("tr", {}, [el("th", { scope: "row", class: "name" }, [el("label", { for: id, text: meal })]), el("td", {}, [select])]));
    });
    return el("section", { class: "map-meals" }, [el("h3", { text: "Where these meals go" }),
      el("p", { class: "small", text: "Spotter keeps breakfast, lunch, dinner and snacks. Say where each of these goes." }),
      el("div", { class: "table-wrap" }, [el("table", { class: "map-pairs map-stack" }, [el("thead", {}, [el("tr", {}, [el("th", { scope: "col", text: "In the file" }), el("th", { scope: "col", text: "In Spotter" })])]), rows])])]);
  }

  // ------------------------------------------------------------ building the rows

  var DELETED = "Deleted in Spotter";
  var TOTALS_SAID = "A totals or summary row, such as Total or Average";
  var JUMP_SAID = "A weigh-in that looks like another unit, left out by your choice";
  // A totals or summary row: its first cell with words is Total, Average or the like, and its date does not read.
  function totalsRow(raw) {
    var first = raw.filter(function (c) { return String(c == null ? "" : c).trim(); })[0];
    return !!first && /^(grand )?(totals?|sum|summary|averages?|avg|mean)\b/i.test(String(first).trim());
  }
  // The rows left out, by reason. Each reason keeps where its rows were (G2): the file lines of its first 10 rows, and
  // the first 10 days they are on where a row's date reads, sent beside left_out as left_lines. A reason added while a
  // file row is read (row) takes that row's line and day; a count of rows that are no entry rows (lines of the column
  // names, a whole file) takes the lines it is given, or none.
  var LINES_KEPT = 10;
  function Left() {
    this.reasons = Object.create(null); this.order = []; this.stated = Object.create(null); this.files = Object.create(null);
    this.where = Object.create(null); this.at = null;
  }
  // The file row being read: its line, and how its day is read where the row is left out before its date is (dayOf).
  Left.prototype.row = function (line, dayOf) { this.at = { line: line, dayOf: dayOf, day: undefined }; };
  Left.prototype.dated = function (day) { if (this.at) this.at.day = day; };
  Left.prototype.none = function () { this.at = null; };
  Left.prototype.add = function (reason, n, lines) {
    if (!(reason in this.reasons)) { this.reasons[reason] = 0; this.order.push(reason); this.where[reason] = { lines: [], dates: [] }; }
    this.reasons[reason] += n || 1;
    var w = this.where[reason], at = this.at;
    (lines || (at ? [at.line] : [])).forEach(function (l) { if (w.lines.length < LINES_KEPT) w.lines.push(l); });
    if (lines || !at) return;
    if (at.day === undefined) at.day = at.dayOf ? at.dayOf() : null;
    if (at.day && w.dates.length < LINES_KEPT && w.dates.indexOf(at.day) < 0) w.dates.push(at.day);
  };
  // A row left out for a stated reason (a deleted mark, a choice of the person's, a row the export sums): the file
  // says so, not the mapping. With no row left, the page names these reasons and not the mapping (nothingMade).
  Left.prototype.state = function (reason, n, lines) { this.add(reason, n, lines); this.stated[reason] = true; };
  // A whole file left out (an export's own records, a file the person left out): never an entry row.
  Left.prototype.file = function (reason, n) { this.state(reason, n); this.files[reason] = true; };
  Left.prototype.ofEntries = function () {
    var self = this;
    return this.order.filter(function (r) { return !self.files[r]; });
  };

  function nothingMade(left) {
    var reasons = left.ofEntries();
    var said = reasons.map(function (r) { return r + ": " + count(left.reasons[r], "row", "rows") + "."; }).join(" ");
    if (reasons.length && reasons.every(function (r) { return left.stated[r]; })) {
      if (reasons.length === 1 && reasons[0] === DELETED) {
        return "Every row in this file is marked deleted, so there is nothing to import: " + count(left.reasons[DELETED], "row is", "rows are") + " left out.";
      }
      return "Every row in this file was left out, so there is nothing to import. " + said;
    }
    // Otherwise the reasons the rows were left out lead, the most rows first: the mapping is named only when a reason
    // is one a mapping makes (no date, no number, nothing in a set).
    if (!reasons.length) return "No row could be made from this mapping. Give the date column and at least one number a Spotter field.";
    var ranked = reasons.slice().sort(function (a, b) { return left.reasons[b] - left.reasons[a]; });
    var lead = "Nothing to import: every row was left out. " + ranked.map(function (r) { return r + ": " + count(left.reasons[r], "row", "rows") + "."; }).join(" ");
    var mappingMade = ranked.some(function (r) { return MAPPING_REASONS.test(r); });
    return mappingMade ? lead + " Check the mapping: give the date column and at least one number a Spotter field." : lead;
  }
  var MAPPING_REASONS = /^(A row with no date|A row with no number|An empty set|A set with no exercise|A cardio row with no (exercise|time)|A food row with no (calories|meal)|A row whose .+ is not a number Spotter can read|A row whose stones and pounds do not read as one weight)$/;
  var REASONS_SENT = 20, REASON_CHARACTERS = 120; // import_file.LEFT_OUT and REASON_CHARACTERS
  Left.prototype.list = function () {
    var self = this;
    return this.order.slice(0, REASONS_SENT).map(function (r) { return { reason: r.slice(0, REASON_CHARACTERS), rows: self.reasons[r] }; });
  };
  // left_lines: for each reason left_out sends whose rows have a line, its words as left_out sends them, the lines and
  // the days. A reason of whole files, with no line, is not in it.
  Left.prototype.lines = function () {
    var self = this, said = Object.create(null); // once a reason's words: two reasons cut to the same words are one
    return this.order.slice(0, REASONS_SENT).filter(function (r) {
      var words = r.slice(0, REASON_CHARACTERS), first = self.where[r].lines.length && !said[words];
      said[words] = true;
      return first;
    }).map(function (r) {
      return { reason: r.slice(0, REASON_CHARACTERS), lines: self.where[r].lines.slice(), dates: self.where[r].dates.slice() };
    });
  };

  // A row's cells by field. colOf: the column each field's value came from, so its number is read in that column's
  // own unit. A field given to two columns is refused before a send (mappingTroubles): only the first is read here.
  function cellsOf(entry, row) {
    var out = { colOf: Object.create(null), before: [] }; // before: the cells of its note while its details were in it
    entry.fields.forEach(function (f, col) {
      if (f === "skip") return;
      var v = String(row[col] == null ? "" : row[col]).trim();
      if (NUMERIC.indexOf(f) >= 0) v = numberAs(v, howOf(entry, col)); // 1,250 sent as 1250, 82,5 as 82.5: as its column reads
      if (entry.kind === "body" && BODY.indexOf(f) >= 0) { if (v && !(out.body || []).some(function (p) { return p[0] === f; })) (out.body = out.body || []).push([f, v, null, col]); return; }
      if (v && (f === "keep_note" || (entry.noted[col] && isDetail(f)))) out.before.push([labelOf(entry.table, col), String(row[col]).trim()]);
      if (f === "keep_note") { if (v) (out.keep = out.keep || []).push([labelOf(entry.table, col), v]); return; }
      if (f === "set_type" && out.set_type === undefined) out.typeLabel = labelOf(entry.table, col);
      if (f === "unit" && v) (out.units = out.units || []).push(v); // each unit column of the row
      if (out[f] === undefined) { out[f] = v; out.colOf[f] = col; }
    });
    return out;
  }

  // Two columns that hold one weight, its stones and its pounds: the row's two cells made the one text a single column
  // would hold, 12 st 4 lb, before anything of the row is read. False when they do not make one weight: pounds with no
  // stones, stones not whole, a row whose unit column names another unit, or pounds of 14 or more. With the pounds blank the stones go alone, as they are written.
  // The one special case of a weight in stones: a field of its own (weight_lb), beside weight.
  function joinStones(cells) {
    if (cells.weight_lb === undefined) return true;
    var text = cells.weight_lb, pair = (cells.body || []).filter(function (p) { return p[0] === "weight"; })[0];
    delete cells.weight_lb;
    delete cells.colOf.weight_lb;
    if (!text) return true;
    var named = cells.metric === undefined ? rowUnit(cells, "weight") : null; // the weight's own unit, whichever unit column says it
    if (named && named !== "st") return false; // a unit of the row's other numbers says nothing of the weight
    var pounds = quantity(text, "weight_unit"), stones = quantity(pair ? pair[1] : cells.weight, "weight_unit");
    if (pounds.kind !== "number" || (pounds.unit && pounds.unit !== "lb") || stones.kind !== "number" || (stones.unit && stones.unit !== "st")) return false;
    var whole = stones.text.replace(/\.0*$/, "") + " st " + pounds.text + " lb";
    if (quantity(whole, "weight_unit").unit !== "st_lb") return false;
    if (pair) pair[1] = whole; else cells.weight = whole;
    return true;
  }

  // A plain number as a file writes it: a sign in front is read (+120 is 120), nothing else beside it.
  function number(text) {
    var v = String(text).trim();
    return /^[-+]?\d+(\.\d+)?$/.test(v) ? parseFloat(v) : null;
  }
  function plainText(text) { return String(text).trim().replace(/^\+/, ""); } // +120 sent as 120

  // A metric named on a row (a biometrics file): only the names Spotter keeps, as they are written. A goal, a ratio
  // or any other metric is not one of them, whatever word it shares with one: "Weight Goal" is not a weigh-in.
  var METRICS = { weight: "weight", "body weight": "weight", bodyweight: "weight", waist: "waist", "waist circumference": "waist",
    hips: "hips", hip: "hips", chest: "chest", arm: "arm", arms: "arm", bicep: "arm", biceps: "arm", "upper arm": "arm",
    thigh: "thigh", thighs: "thigh", steps: "steps", "step count": "steps", water: "water_ml", sleep: "sleep_hours",
    "resting heart rate": "resting_hr", "resting hr": "resting_hr",
    // Spotter's own names for them, as its measurements.csv writes each kind
    water_ml: "water_ml", sleep_hours: "sleep_hours", resting_hr: "resting_hr" };
  function metricOf(name) { return own(METRICS, norm(name).replace(/\s+/g, " ")); }
  // The unit a row names for one of its fields in a unit column, as that field takes it, or null: a row may name several
  // (Weight unit, Distance unit), each for the numbers it is a unit of. Steps are also counted in "count".
  function rowUnit(cells, field) {
    var list = cells.units || [];
    for (var k = 0; k < list.length; k++) {
      var token = tokenOf(list[k]);
      if (token === "m" && takes(field, token) === "min") continue; // an m in a unit column is metres, never minutes
      var u = field === "steps" && /^(steps?|count)$/i.test(list[k]) ? "steps" : takes(field, token);
      if (u) return u;
    }
    return null;
  }
  // Whether a unit column of the row names a unit that none of the file's fields takes (a weight in slugs, water in
  // cups): the row is left out with its reason, never read in another unit.
  var UNIT_SAID = "A measure in a unit Spotter does not take for it";
  function strangeUnit(entry, cells) {
    var fields = cells.metric !== undefined ? [metricOf(cells.metric)] : entry.fields.filter(function (f) { return measured(f) && !isDetail(f); });
    if (!fields[0]) return false; // nothing with a unit, or a measure Spotter does not keep: its own reason says so
    return (cells.units || []).some(function (u) { return !fields.some(function (f) { return rowUnit({ units: [u] }, f); }); });
  }
  // A number of a field kept in one unit, in that unit: turned where its cell, its row or its column's name says another
  // (in that order), else as written. A time may be written as a clock (1h 12m). said counts each unit turned.
  function inOwnUnit(entry, cells, field, text, col, said) {
    var mine = own(FIXED, field), v = String(text == null ? "" : text).trim();
    if (!mine || OWN_ONLY[field] || !v) return v;
    var q = quantity(v, field), n = q.kind === "number" ? q.n : SPOTTER_NUMBER.test(v) ? parseFloat(v) : null, from = q.unit;
    if (n === null) {
      n = turnsOf("s", mine) ? clockSeconds(v) : null;
      if (n === null) return v;
      if (mine !== "h") return v; // a clock in a time taken is read where its seconds or minutes are (minutesOf, secondsOf)
      from = "s";
    }
    var header = entry.table.headerless || col === undefined ? null : takes(field, headerParts(entry.table.headers[col]).unit);
    from = from || rowUnit(cells, field) || header || mine;
    if (from === mine) return q.unit ? q.text : v;
    if (from !== "s" || q.unit || mine !== "h") turnedSaid(said, from, mine);
    n = turned(n, from, mine);
    return String(WHOLE_ONLY[field] ? Math.round(n) : n);
  }
  var WHOLE_ONLY = { water_ml: true }; // kept in whole numbers: 0.3333 litres is 333 ml
  function turnedSaid(said, from, to) { var k = from + "|" + to; said.turned[k] = (said.turned[k] || 0) + 1; }
  function turnedWords(said) { // what the page turned before sending, one line, "" with nothing turned
    var parts = Object.keys(said.turned).map(function (k) {
      var x = k.split("|");
      return count(said.turned[k], "number", "numbers") + " in " + (TOKEN_WORDS[x[0]] || x[0]) + " into " + (TOKEN_WORDS[x[1]] || x[1]);
    });
    return parts.length ? "Turned into the unit Spotter keeps: " + parts.join(", ") + "." : "";
  }

  function bodyRows(entry, cells, dates, out, left, read, said) {
    var id = cells.source_id && entry.shape && entry.shape.prefix ? entry.shape.prefix + ":" + cells.source_id : cells.source_id;
    var pairs = [];
    // [field, value, unit named, column]. A unit column names the unit of each of the row's numbers it is a unit of
    // (rowUnit); a row that names a unit Spotter does not take was left out before (strangeUnit).
    (cells.body || []).forEach(function (p) { pairs.push([p[0], p[1], p[2] || (cells.metric === undefined ? rowUnit(cells, p[0]) : null), p[3]]); });
    if (cells.metric !== undefined && cells.amount !== undefined) {
      var target = metricOf(cells.metric);
      if (!target) { left.add("A measure Spotter does not keep, such as a goal"); return; }
      if (cells.amount) pairs.push([target, cells.amount, rowUnit(cells, target), unitField(target) ? cells.colOf.metric : cells.colOf.amount]);
    }
    if (!pairs.length) { left.add("A row with no number"); return; }
    var made = [];
    for (var k = 0; k < pairs.length; k++) {
      var p = pairs[k], got = unitField(p[0]) ? read(p[0], p[1], p[2], p[3]) : { value: plainText(inOwnUnit(entry, cells, p[0], p[1], p[3], said)), units: null };
      if (got === null) return;
      var row = p[0] === "weight" ? { kind: "bodyweight", date: dates.timed, weight: got.value } : { kind: "measurement", date: dates.day, measurement_kind: p[0], value: got.value };
      if (got.units) row.units = got.units;
      made.push(row);
    }
    made.forEach(function (row, k) {
      if (id && k === 0) row.source = { id: id };
      out.push(row);
    });
  }

  // A time as a file writes it: 1:02:03 (hours), 28:15 (minutes and seconds), 1h 12m, 52m, 45s. Its seconds, or null.
  function clockSeconds(text) {
    var v = String(text == null ? "" : text).trim(), m;
    if ((m = /^(\d+):([0-5]?\d):([0-5]?\d)(\.\d+)?$/.exec(v))) return +m[1] * 3600 + +m[2] * 60 + +m[3] + (m[4] ? +m[4] : 0);
    if ((m = /^(\d+):([0-5]?\d)(\.\d+)?$/.exec(v))) return +m[1] * 60 + +m[2] + (m[3] ? +m[3] : 0);
    m = /^(?:(\d+)\s*h(?:ours?|rs?)?)?\s*(?:(\d+)\s*m(?:in(?:ute)?s?)?)?\s*(?:(\d+)\s*s(?:ec(?:ond)?s?)?)?$/i.exec(v);
    if (m && (m[1] || m[2] || m[3])) return (+m[1] || 0) * 3600 + (+m[2] || 0) * 60 + (+m[3] || 0);
    return null;
  }
  function timeIn(text, per) { // a time cell in seconds (per 1) or minutes (per 60): a plain number in that unit, or a clock
    var n = number(text);
    if (n !== null) return n * per;
    return clockSeconds(text);
  }

  function minutesOf(cells) {
    if (cells.minutes) { var a = number(cells.minutes) !== null ? null : clockSeconds(cells.minutes); return a === null ? plainText(cells.minutes) : a / 60; }
    if (cells.seconds) { var s = timeIn(cells.seconds, 1); return s === null ? cells.seconds : s / 60; }
    if (cells.clock) { var c = clockSeconds(cells.clock); return c === null ? cells.clock : c / 60; }
    return "";
  }

  function secondsOf(cells) { // a set's time in seconds, as the file gives it: seconds, or minutes
    if (cells.seconds) { var s = number(cells.seconds) !== null ? null : clockSeconds(cells.seconds); return s === null ? plainText(cells.seconds) : String(s); }
    if (cells.minutes) { var m = timeIn(cells.minutes, 60); return m === null ? cells.minutes : String(Math.round(m * 1000) / 1000); }
    if (cells.clock) { var c = clockSeconds(cells.clock); return c === null ? cells.clock : String(c); }
    return "";
  }

  // A number cell: {kind: empty}, {kind: number, n, text, unit}, {kind: range, lo, hi, unit} or {kind: bad}. u: the
  // choice of units, or the field, whose units a number may carry beside it (60kg, 135 lb, 5.2 km, 2.5 L), or null when
  // none may. A weight in stones and pounds is a number in st_lb, its text as written; with 14 pounds or more it is bad,
  // stones true.
  function quantity(text, u) {
    var v = String(text == null ? "" : text).trim(), m;
    function unitIn(word) { return word && u ? takes(u, tokenOf(word)) : null; }
    if (!v) return { kind: "empty" };
    if (u && (u === "weight_unit" || groupOf(u) === "weight_unit") && (m = STONES_CELL.exec(v))) {
      return parseFloat(m[1]) < 14 ? { kind: "number", n: parseFloat(v), text: v, unit: "st_lb" } : { kind: "bad", stones: true };
    }
    if ((m = /^([-+]?\d+(?:\.\d+)?)\s*([a-z%][a-z\/.]*)?$/i.exec(v))) {
      if (m[2] && !unitIn(m[2])) return { kind: "bad" };
      return { kind: "number", n: parseFloat(m[1]), text: m[1].replace(/^\+/, ""), unit: unitIn(m[2]) };
    }
    if ((m = /^(\d+(?:\.\d+)?)\s*([a-z]+)?\s*(?:-|\u2013|to)\s*(\d+(?:\.\d+)?)\s*([a-z]+)?$/i.exec(v))) {
      var a = unitIn(m[2]), b = unitIn(m[4]);
      if ((m[2] && !a) || (m[4] && !b) || (a && b && a !== b)) return { kind: "bad" };
      return { kind: "range", lo: parseFloat(m[1]), hi: parseFloat(m[3]), unit: a || b };
    }
    return { kind: "bad" };
  }
  var NUMBER_FIELDS = ["weight", "reps", "sets", "distance", "distance_m", "speed"];
  function rangesIn(entry) { // rows whose mapped number cells write a range
    var cols = [];
    entry.fields.forEach(function (f, col) { if (NUMBER_FIELDS.indexOf(f) >= 0 || (entry.kind === "body" && unitField(f))) cols.push([col, measured(f) ? f : null]); });
    if (!cols.length) return 0;
    return entry.table.rows.filter(function (r) { return cols.some(function (c) { return quantity(r[c[0]], c[1]).kind === "range"; }); }).length;
  }

  // A mapped number Spotter cannot read (G3, the owner's ruling of 2026-12-21): its file row is left out before its
  // rows are grouped into a session or a day's food, with its line and a reason naming the column, so one such cell
  // (20kg db, 300 kcal, ten) never takes the rest of its session or meal with it. A cell reads when the page reads it
  // (a number with a unit beside it where its field takes one, a range where its field takes one, a time written as a
  // clock), or when it is a number as Spotter reads one sent as text (rules.NUMBER_TEXT: 5., .5). The sets column
  // keeps its own reason. Null when every mapped number of the row reads.
  var SPOTTER_NUMBER = /^\s*[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)\s*$/;
  var TIMES = { seconds: true, minutes: true, clock: true };
  function readsAsNumber(field, text, metric) {
    var v = String(text == null ? "" : text).trim();
    if (!v || SPOTTER_NUMBER.test(v)) return true;
    var target = field === "amount" ? metric : field, u = measured(target) ? target : null;
    if (unitField(target) || NUMBER_FIELDS.indexOf(target) >= 0) return quantity(v, u).kind !== "bad";
    // A time as a clock. Sleep is in hours, so 7:30 (7 minutes 30 as a time taken) does not read, and 7h 30m does.
    if (TIMES[field] || (target === "sleep_hours" && /[hms]|:.*:/i.test(v))) if (clockSeconds(v) !== null) return true;
    // Calories take a bare number only: the one field whose unit is not read beside its number in a cell.
    return !!u && FIXED[target] !== "kcal" && quantity(v, u).kind === "number";
  }
  function unreadableIn(entry, cells) {
    var label = function (col) { return labelOf(entry.table, col).replace(/\s+/g, " ").slice(0, 60); };
    var pairs = (cells.body || []).map(function (p) { return [p[0], p[1], p[3]]; }); // a weigh-in's or a body size's
    Object.keys(cells.colOf).forEach(function (f) {
      if (f === "sets" || isDetail(f) || (NUMERIC.indexOf(f) < 0 && !TIMES[f])) return;
      if (f === "amount") { // read in its metric's unit; a row of a metric Spotter does not keep is left out for that
        var metric = cells.metric === undefined ? null : metricOf(cells.metric);
        if (metric) pairs.push([f, cells[f], cells.colOf[f], metric]);
        return;
      }
      pairs.push([f, cells[f], cells.colOf[f]]);
    });
    for (var k = 0; k < pairs.length; k++) {
      if (unitField(pairs[k][3] || pairs[k][0]) === "weight_unit" && quantity(pairs[k][1], "weight_unit").stones) return STONES_UNREAD;
      if (!readsAsNumber(pairs[k][0], pairs[k][1], pairs[k][3])) return "A row whose " + label(pairs[k][2]) + " is not a number Spotter can read";
    }
    return null;
  }

  // Where a set with no weight and no reps goes: a lift that records a time, or a distance and a time, when Spotter
  // reads the name as one surely (a name, an alias, a word's pick, or the person's own choice of a lift); else cardio.
  // A name kept as the person's own counts only once they chose it, or a Spotter export's own_exercises.csv holds it:
  // never on the guess alone, so a set of only a time stays cardio until they say.
  // A hold (rule 4): a set of only a time in seconds, of a name on neither Spotter list, is a set of the person's own
  // lift that records a time, never cardio (where a hold under a minute is refused). A time in minutes, or with a
  // distance, stays cardio's.
  function holdOf(name, cells) {
    return !!cells && !!cells.seconds && !cells.minutes && !cells.clock && !cells.distance && !cells.distance_m &&
      ownable("lift", name) && ownable("cardio", name);
  }
  function timedLift(name, cells) {
    var mine = state.names.lift[name];
    if (holdOf(name, cells) && !(mine && mine !== OWN && mine !== LEFT && recordsOf(mine) === "reps")) return true;
    if (mine === OWN) { var o = ownSetting("lift", name); return (o.file || o.chosen) && ownRecords(name) !== "reps"; }
    if (mine === undefined && fromFile("lift", name) && ownable("lift", name)) return ownRecords(name) !== "reps";
    var lift = mine !== undefined && mine !== "" && mine !== LEFT ? mine : null;
    if (!lift) { var r = readName(name, "lift"); if (r.how === "exact" || r.how === "read" || r.how === "picked") lift = r.suggestion; }
    return !!lift && recordsOf(lift) !== "reps";
  }

  // Every row the mapping makes, as import_entries takes them, and what the page says before anything is sent: the
  // names it reads (found, with each one's rows), the names not chosen yet, the reasons rows are left out, and notes.
  // Columns kept as a note (Stage 9): each entry's lines, "column, exercise: value" for a session's sets (the value
  // once when every set of that exercise holds it, else set by set), "column: value" for any other kind, after the
  // entry's own notes. An entry's notes hold at most NOTE_LENGTH characters. A note the page made, of columns kept or of
  // a day's notes joined, is cut from the end past it, and the page and the preview say how many entries and characters
  // (cutOf, by the row or the food that carries the note, read when a send is made). One cell sent as it stands is never
  // cut: Spotter refuses it past the limit, with the reason. Nothing is cut unsaid.
  function cleanNote(v) { return String(v).replace(/[\u0000-\u0008\u000b-\u001f\u007f]/g, " "); }
  function noteKeeper() { return { kept: Object.create(null), order: [], sets: Object.create(null) }; }
  function keepSet(keeper, exercise, pairs) {
    var n = keeper.sets[exercise] = (keeper.sets[exercise] || 0) + 1;
    pairs.forEach(function (p) {
      var k = p[0] + "\u0000" + exercise;
      if (!keeper.kept[k]) { keeper.kept[k] = { label: p[0], exercise: exercise, values: [] }; keeper.order.push(k); }
      keeper.kept[k].values.push([n, cleanNote(p[1])]);
    });
  }
  function keptText(keeper) {
    return keeper.order.map(function (k) {
      var x = keeper.kept[k], same = x.values.every(function (v) { return v[1] === x.values[0][1]; });
      var all = x.values.length === keeper.sets[x.exercise];
      return x.label + ", " + x.exercise + ": " + (same && all ? x.values[0][1] : x.values.map(function (v) { return "set " + v[0] + " " + v[1]; }).join(", "));
    }).join("\n");
  }
  var cutOf = new WeakMap();
  function cutNote(row, whole, said) { // the one cut: a note the page made, onto the row or food that carries it
    var points = codepoints(whole);
    if (points.length > NOTE_LENGTH) {
      cutOf.set(row, points.length - NOTE_LENGTH);
      said.cut++; said.cutChars += points.length - NOTE_LENGTH;
      whole = points.slice(0, NOTE_LENGTH).join("");
    }
    row.notes = whole;
  }
  // An entry's note, the one way for every kind. texts: its notes as the file holds them, a list (a day's can be
  // several). kept: the text of the columns kept as a note, "" with none.
  function withKept(row, texts, kept, said) {
    var notes = texts.filter(Boolean);
    if (kept || notes.length > 1) cutNote(row, notes.concat(kept || []).join("\n"), said);
    else if (notes.length) row.notes = notes[0];
  }
  function keptOf(pairs) { return (pairs || []).map(function (p) { return p[0] + ": " + cleanNote(p[1]); }).join("\n"); }
  // The note an entry had when its details were kept in it, where that is not the note it has now: an earlier import of the
  // row is known by it (imports._row_keys). Called after withKept, with the same texts and the cells kept then (before).
  function noteBefore(row, texts, kept) {
    var whole = codepoints(texts.filter(Boolean).concat(kept || []).join("\n")).slice(0, NOTE_LENGTH).join("").trim();
    if (whole !== String(row.notes || "").trim()) row.notes_before = whole;
  }

  // Whether a file that only goes with another (its shape's beside) is used: that one, of its folder, is in the send.
  function besideUsed(entry) {
    return state.entries.some(function (e) {
      return e.shape && e.shape.id === entry.shape.beside && (e.table.folder || "") === (entry.table.folder || "") && !leftOutFile(e);
    });
  }
  // A day's order as Spotter keeps it (measure_store.order): the events with a known time by it, then the others, each
  // by id. An id is compared as a number, so 2 comes before 10.
  function inDayOrder(a, b) {
    var x = Date.parse(a.at), y = Date.parse(b.at);
    if (isNaN(x) !== isNaN(y)) return isNaN(x) ? 1 : -1;
    return (isNaN(x) ? 0 : x - y) || Number(a.id) - Number(b.id);
  }

  // When an entry of a Spotter export began, as its metadata file has it (t), on the entry's own day: as it was said, or,
  // where the clock it was said by was on another day, in the zone the entry's day was taken in. "" with none.
  function beganOn(t, day) {
    if (t.original.slice(0, 10) === day && /(Z|[+-]\d{2}:?\d{2})$/.test(t.original)) return t.original;
    var at = Date.parse(t.at);
    if (isNaN(at)) return "";
    var wall = wallOf(at, t.zone), second = Math.floor(at / 1000) * 1000;
    return new Date(wall).toISOString().slice(0, 19) + offsetText(Math.round((wall - second) / 60000));
  }
  // What a file says of a whole workout or entry (its), and what its metadata file has beside it.
  function withTimes(its, t, day) {
    if (!t) return its;
    var out = { values: Object.create(null), kept: its.kept.concat(t.whole.kept) }, start = beganOn(t, day);
    [t.whole.values, its.values].forEach(function (from) { Object.keys(from).forEach(function (name) { out.values[name] = from[name]; }); });
    if (start.slice(0, 10) === day) out.values.start = { value: start, label: "original_time", text: start };
    else if (start) out.kept.push(["occurred_at", t.at, "It is not on the entry's day."]);
    return out;
  }

  // A file whose every column is left out: it sends nothing, saves no mapping and records no shape (rule 7).
  function allLeftOut(e) { return e.fields.every(function (f) { return f === "skip"; }); }
  function leftOutFile(e) { return e.kind === "none" || (e.shape && e.shape.kind === "none") || allLeftOut(e); }

  function build() {
    var rows = [], left = new Left(), notes = [], missing = Object.create(null), tooMany = false, setsMade = 0;
    var said = { zero: 0, dropped: 0, cut: 0, cutChars: 0, tooManySets: false, turned: Object.create(null), noted: Object.create(null), rides: 0, summed: 0, byTime: false, apart: 0, over: 0 }, found = [], foundAt = Object.create(null), unchosen = [];
    var call = { weight_unit: sendUnit("weight_unit"), distance_unit: sendUnit("distance_unit"), length_unit: sendUnit("length_unit") };
    // A set made with no weight column (a pull-up's reps) is sent at 0: with no weight column anywhere, 0 kg, and no
    // unit is asked for a number that is not there (rule 8).
    var weighed = allSlots().some(function (s) { return s.group === "weight_unit"; });
    if (!call.weight_unit && !weighed) call.weight_unit = BASE.weight_unit;
    state.shapes = liftShapes();
    var entryNames = state.entries.map(function () { return { lift: Object.create(null), cardio: Object.create(null) }; });
    // Each name is read once, up to the page's bound: past it no name is read or drawn, and Preview says how to
    // split the file (rule 5).
    function named(list, name, index) {
      var key = list + "|" + name;
      if (!foundAt[key]) {
        if (found.length >= LIMITS.names) { tooMany = true; return ""; }
        foundAt[key] = { list: list, name: name, rows: 0 }; found.push(foundAt[key]);
      }
      foundAt[key].rows++;
      entryNames[index][list][name] = true;
      var chosen = chosenName(list, name);
      if (chosen === "" && unchosen.indexOf(name) < 0) unchosen.push(name);
      return chosen;
    }
    // A Spotter export's sessions (lift_sessions.csv) and its weigh-ins as logged (weight_metadata.csv), each found
    // by id inside its own folder of the zip only (rule 3): a set of b/ never takes a session of a/.
    // A folder's measurement_events.csv gives each kind and day its live events' notes, in the day's order (dayNotes).
    var sessionsIn = Object.create(null), weightsIn = Object.create(null), dayNotes = Object.create(null);
    var timesIn = { lift: Object.create(null), cardio: Object.create(null) }; // when each entry began, by its folder and id
    state.entries.forEach(function (e) {
      if (!e.shape) return;
      var h = e.table.headers.map(norm), folder = e.table.folder || "";
      if (e.shape.sessions) {
        var byId = sessionsIn[folder] || (sessionsIn[folder] = Object.create(null));
        e.table.rows.forEach(function (r) {
          var its = detailsOf(e, "lift", "whole", r, cellsOf(e, r), null, said);
          byId[r[h.indexOf("id")]] = { whole: its, date: r[h.indexOf("date")], notes: r[h.indexOf("notes")], deleted: String(r[h.indexOf("deleted_at")] || "").trim() };
        });
      }
      // the number and unit each weigh-in was written with, sent in place of bodyweight.csv's kg, so one logged in
      // lb comes back in lb (Spotter converts it, as it did): shown as used, and only while the person keeps it on
      if (e.shape.weights && e.logged) {
        var w = weightsIn[folder] || (weightsIn[folder] = Object.create(null));
        e.table.rows.forEach(function (r) {
          w[r[h.indexOf("id")]] = { value: String(r[h.indexOf("original_value")] || "").trim(), unit: norm(r[h.indexOf("original_unit")]) };
        });
      }
      var cell = function (r, name) { return String(r[h.indexOf(name)] == null ? "" : r[h.indexOf(name)]).trim(); };
      if (e.shape.times && besideUsed(e)) {
        var begun = timesIn[e.shape.times][folder] || (timesIn[e.shape.times][folder] = Object.create(null));
        e.table.rows.forEach(function (r) {
          begun[cell(r, "id")] = { at: cell(r, "occurred_at"), original: cell(r, "original_time"), zone: cell(r, "zone"),
            whole: detailsOf(e, e.shape.times, "whole", r, cellsOf(e, r), null, said) };
        });
      }
      if (e.shape.events) {
        e.table.rows.map(function (r) {
          return { key: norm(cell(r, "kind")) + "|" + cell(r, "date"), id: cell(r, "id"), at: cell(r, "occurred_at"), deleted: cell(r, "deleted_at"), notes: cell(r, "notes") };
        }).filter(function (x) { return !x.deleted && x.notes; }).sort(inDayOrder).forEach(function (x) {
          var days = dayNotes[folder] || (dayNotes[folder] = Object.create(null));
          (days[x.key] = days[x.key] || []).push(x.notes);
        });
      }
    });
    state.entries.forEach(function (entry, index) {
      var table = entry.table, kind = entry.kind, folder = table.folder || "";
      var sessionsById = own(sessionsIn, folder), weightsById = own(weightsIn, folder);
      // when the entry of a Spotter file began, by its id in that file (withTimes)
      function begunOf(id) { var byId = entry.shape && besideOf[entry.shape.id] ? own(timesIn[besideOf[entry.shape.id]], folder) : null; return byId && id ? own(byId, id) : null; }
      var notesByDay = entry.shape && entry.shape.id === "spotter_measurements" ? own(dayNotes, folder) : null;
      left.none(); // no file row is being read: a whole file, or the lines of the column names, takes no row's line
      if (leftOutFile(entry)) {
        if (!(entry.shape && (entry.shape.sessions || entry.shape.own || entry.shape.manifest || (entry.shape.weights && entry.logged) || (entry.shape.beside && besideUsed(entry))))) {
          left.file(entry.shape ? (entry.shape.weights ? "Not used: each weigh-in's logged number and unit" : entry.shape.reason) :
            entry.guessedNone ? "Not imported: no column reads as a Spotter field" : "A file you left out", table.rows.length);
        }
        return;
      }
      // A number as written, in its file's unit or the unit written beside it: a unit that is not the send's is
      // named on its row (or set), and Spotter converts it once (seen, ownUnits). Two units of one kind in one row
      // leave it out (why). A range takes the person's choice, else its row is left out. Not a number: sent as
      // written, for Spotter's own check to refuse in its words. Metres, which no send names, are sent in km.
      var why = { r: "" }, seen = Object.create(null);
      function ownUnits() {
        // A speed's unit is its own (speed_unit), named only where the row's distance is in the other one: with one
        // unit for both, distance_unit names it for both, as before.
        var out = null, named = {};
        Object.keys(seen).forEach(function (u) { if (u !== "speed_unit") named[u] = seen[u]; });
        if (seen.speed_unit && !seen.distance_unit) named.distance_unit = seen.speed_unit;
        Object.keys(named).forEach(function (u) { if (named[u] !== call[u]) (out = out || {})[u] = named[u]; });
        if (seen.speed_unit && seen.speed_unit !== named.distance_unit) (out = out || {}).speed_unit = seen.speed_unit;
        return out;
      }
      // col: the column the number came from, read in that column's own unit (its slot); group: the slot's group
      // where it is not the field's own (a metric's).
      function read(field, text, named, col, group) {
        var u = unitField(field), q = quantity(text, measured(field) ? field : null);
        if (q.kind === "empty") return "";
        if (q.kind === "bad") return String(text).trim();
        var n;
        if (q.kind === "range") {
          var how = entry.options.ranges;
          if (how !== "low" && how !== "high") { why.r = "A range, such as 8-10, where one number goes"; return null; }
          n = how === "low" ? q.lo : q.hi;
        } else n = q.n;
        var plain = q.kind === "number" && !q.unit && !named, written = q.kind === "number" ? q.text : String(n);
        if (!u) return plain ? q.text : String(n);
        var g = group || groupOf(field);
        var from = q.unit || named || (col === undefined ? "" : unitAt(entry, g, col));
        if (!from) { missing[g] = true; return written; }
        // Each number is sent in a unit named for it: its own where Spotter takes it, else Spotter's own, turned here.
        var to = from === "st_lb" ? from : sentUnit(u, from), key = field === "speed" ? "speed_unit" : u;
        if (from !== to) {
          if (key === "speed_unit") written = String(turned(n, from, "km/h"));
          else written = String(turned(n, from, to));
          turnedSaid(said, from, key === "speed_unit" ? "km/h" : to);
        }
        if (!call[u]) call[u] = to;
        seen[key] = to;
        return written;
      }
      function readAll(cells, fields) { // false: the row is left out, its reason in why
        seen = Object.create(null);
        for (var k = 0; k < fields.length; k++) {
          var f = fields[k];
          if (cells[f] === undefined || cells[f] === "") continue;
          var v = f === "distance_m" ? readMetres(cells) : read(f, cells[f], rowUnit(cells, f), cells.colOf[f]);
          if (v === null) return false;
          cells[f] = v;
        }
        return true;
      }
      function readMetres(cells) { // a distance kept in metres: a range by the person's choice, then in its own unit
        var q = quantity(cells.distance_m, "distance_m");
        if (q.kind !== "range") return inOwnUnit(entry, cells, "distance_m", cells.distance_m, cells.colOf.distance_m, said);
        var picked = read("reps", q.lo + "-" + q.hi, null); // (the choice alone: a field with no unit)
        return picked === null ? null : inOwnUnit(entry, cells, "distance_m", picked + (q.unit ? " " + q.unit : ""), cells.colOf.distance_m, said);
      }
      var mapped = entry.fields.map(function (f, col) { return f === "skip" ? -1 : col; }).filter(function (c) { return c >= 0; });
      var dateCol = dateColOf(entry.fields), startCol = entry.fields.indexOf("start"), timeCol = entry.fields.indexOf("time");
      // A date with the time of day of its own column after it, read as one: 2026-12-10 7:30 AM.
      function withTime(dateText, r) {
        var t = timeCol >= 0 ? String(r[timeCol] == null ? "" : r[timeCol]).trim() : "";
        return t && dateText ? String(dateText).trim() + " " + t : dateText;
      }
      // A weigh-in's time as written in the person's own time is kept, unless every time in the file is midnight: a
      // date written with a time it does not hold.
      function hasTime(d) { return !!d && d.length > 10 && !/^T00:00:00(?![.])/.test(d.slice(10)); }
      var timed = kind === "body" && entry.zone === "local" && dateCol >= 0 && table.rows.some(function (r) {
        return hasTime(parseDate(withTime(r[dateCol], r), entry.format, "utc"));
      });
      // A moment a cell gives, with its zone: its own date and time, or a time of day on the row's day. "" where it
      // holds no time, as when every start in the file is midnight; null where it does not read.
      function momentOf(text, day, zone) { return parseDate(text, entry.format, zone, true) || parseDate(day + " " + String(text).trim(), "iso", zone, true); }
      var clocked = startCol >= 0 && table.rows.some(function (r) { return hasTime(momentOf(r[startCol], "2000-01-01", "utc")); });
      function onDay(date, minutes) {
        return { day: dayOf(date), minutes: minutes, moment: function (text) { var d = momentOf(text, date.slice(0, 10), entry.zone); return d && (!clocked || d.length <= 10) ? "" : d; } };
      }
      // sessions and days of food, each with the file lines of the rows it is made of (sessionLines, foodLines: G3)
      var lifted = []; // each row of lift sets, before the workouts are told
      var sessions = Object.create(null), sessionOrder = [], foods = Object.create(null), foodOrder = [], keepers = Object.create(null), befores = Object.create(null);
      // and how many sets each line of a session made, beside its lines (sessionSets)
      var sessionLines = Object.create(null), sessionSets = Object.create(null), foodLines = Object.create(null);
      // the column names repeated inside the file: left out when it was read, and counted here (parseDelimited)
      if (table.repeats) left.state("The column names repeated inside the file", table.repeats, table.repeatLines || []);
      // rows of a weigh-in column that look like another unit, by row: the person's choice for them (jumpsOf)
      var jumpCol = Object.keys(entry.jumps || {}).map(Number)[0], jump = jumpCol === undefined ? null : entry.jumps[jumpCol];
      // the cells the column names name: at the row width the person chose (G1), a row at least that long but
      // shorter than the widest is read with its last cells empty, as the page said beside the file
      var namedWidth = entry.atWidth && table.width ? table.width.named.length : table.headers.length;
      table.rows.forEach(function (raw, rowAt) {
        var line = lineOf(table, rowAt);
        left.row(line, function () { // a row left out before its date is read: its day, where its date cell reads
          var d = dateCol >= 0 && entry.format ? parseDate(withTime(raw[dateCol], raw), entry.format, entry.zone) : null;
          return d ? dayOf(d) : null;
        });
        if (raw.length > table.headers.length) { // cells past the last column: read when empty, else the file's strictness
          if (raw.slice(table.headers.length).some(function (c) { return String(c).trim() !== ""; })) {
            left.add("A row with values in more cells than its header names, so its columns cannot be told");
            return;
          }
          raw = raw.slice(0, table.headers.length);
        }
        if (raw.length < namedWidth) { left.add("A row with fewer cells than its header names, so its columns cannot be told"); return; }
        if (raw.length < table.headers.length) raw = raw.concat(new Array(table.headers.length - raw.length).fill(""));
        if (mapped.some(function (col) { return String(raw[col] == null ? "" : raw[col]).length > LIMITS.cellChars; })) {
          left.add("A row with a cell longer than " + count(LIMITS.cellChars, "character", "characters"));
          return;
        }
        var cells = cellsOf(entry, raw), dateRaw = withTime(cells.date === undefined ? cells.start : cells.date, raw), notesText = cells.notes;
        if (entry.shape && entry.shape.joined) {
          // a Spotter set's date and notes are its session's, found in lift_sessions.csv of its own folder by the
          // session column the page shows as used; with that column left out, the set has no date
          if (entry.fields.indexOf("session") < 0) { left.state("A set whose session_id is left out, so its date cannot be found"); return; }
          var session = sessionsById ? own(sessionsById, cells.session) : null;
          if (!session) { left.add("A set whose session is not in the file"); return; }
          if (session.deleted) { left.state(DELETED); return; }
          dateRaw = session.date; notesText = session.notes;
          cells.workout = "spotter:" + cells.session;
        }
        if (cells.deleted) { left.state(DELETED); return; }
        if (entry.options.totals && norm(cells.meal) === "total") { left.state("Each day's Total row, the sum of its groups"); return; }
        if (totalsRow(raw) && !(entry.format && parseDate(dateRaw, entry.format, entry.zone))) { left.state(TOTALS_SAID); return; }
        if (!entry.format && dateRaw) { left.add("A date whose format is not chosen yet"); return; }
        var date = parseDate(dateRaw, entry.format, entry.zone);
        if (!date) { left.add(dateRaw ? "A date that does not read in the format chosen" : "A row with no date"); return; }
        if (/2$/.test(entry.format) && +date.slice(0, 4) > thisYear()) { // 2-digit years: 99 could be 1999 or 2099 (rule 1)
          left.dated(null); // its day is the one thing that cannot be told
          left.add("A date whose 2-digit year reads past this year, so 19 could be meant");
          return;
        }
        left.dated(dayOf(date));
        if (!joinStones(cells)) { left.add(STONES_UNREAD); return; }
        if (strangeUnit(entry, cells)) { left.add(UNIT_SAID); return; }
        // a mapped number Spotter cannot read: this file row alone is left out, before any grouping (G3)
        var unreadable = unreadableIn(entry, cells);
        if (unreadable && kind !== "food") { left.add(unreadable); return; }
        if (kind === "body") {
          why.r = "";
          var logged = weightsById && entry.shape && entry.shape.id === "spotter_bodyweight" && cells.source_id ? own(weightsById, cells.source_id) : null;
          if (logged && logged.value && (logged.unit === "kg" || logged.unit === "lb") && cells.body) cells.body = [["weight", logged.value, logged.unit, cells.body[0][3]]];
          if (jump && jump.at[rowAt]) {
            var choice = entry.jumpChoice[jumpCol];
            if (choice === "out") { left.state(JUMP_SAID); return; }
            var other = otherUnit(unitAt(entry, "weight_unit", jumpCol));
            if (choice === "other" && other) (cells.body || []).forEach(function (p) { if (p[3] === jumpCol) p[2] = other; });
          }
          var before = rows.length;
          bodyRows(entry, cells, { day: date, timed: timed ? parseDate(dateRaw, entry.format, entry.zone, true) : date }, rows, left, function (f, v, named, col) {
            seen = Object.create(null);
            var out = read(f, v, named, col, entry.fields[col] === "metric" ? unitField(f) : null);
            if (out === null) { left.add(why.r); return null; }
            return { value: out, units: ownUnits() };
          }, said);
          // one line can make several entries (a weight and a waist): its note goes on the first
          var dayOwn = notesByDay && cells.metric !== undefined ? own(notesByDay, norm(cells.metric) + "|" + dayOf(date)) || [] : [];
          if (rows.length > before) withKept(rows[before], [cells.notes].concat(dayOwn), keptOf(cells.keep), said);
          for (var b = before; b < rows.length; b++) { rowFile.set(rows[b], entry); rowLines.set(rows[b], [line]); }
          return;
        }
        // every other number kept in one unit (a time, a heart rate, a food's grams), in that unit
        Object.keys(cells.colOf).forEach(function (f) {
          if (f !== "distance_m" && own(FIXED, f) && !isDetail(f)) cells[f] = inOwnUnit(entry, cells, f, cells[f], cells.colOf[f], said);
        });
        if (kind === "food") {
          var meal = own(MEALS, norm(cells.meal)) || state.meals[cells.meal];
          if (!meal) { left.add(cells.meal ? "A meal not placed yet" : "A food row with no meal"); return; }
          if (!cells.kcal) { left.add("A food row with no calories"); return; }
          if (unreadable) { left.add(unreadable); return; } // the rest of its day's food is sent (G3)
          var app = entry.shape && entry.shape.app !== "Spotter" ? entry.shape.app + " " : "";
          var item = { description: cells.description || (app + meal + " total").replace(/^./, function (c) { return c.toUpperCase(); }), kcal: cells.kcal, meal: meal };
          // The macros and the portion as the file writes them, for a meal's or a day's total too: a blank cell is no
          // number, never 0. Spotter works none of them out (imports._food_kept).
          ["protein_g", "carbs_g", "fat_g"].forEach(function (f) { if (cells[f]) item[f] = cells[f]; });
          if (cells.portion) item.portion = cells.portion_unit ? cells.portion + " " + cells.portion_unit : cells.portion;
          if (spotterFood(entry)) SPOTTER_FOOD.forEach(function (f) { if (cells[f]) item[f] = cells[f]; });
          withKept(item, [cells.notes], keptOf(cells.keep), said);
          var day = date;
          if (!foods[day]) { foods[day] = []; foodLines[day] = []; foodOrder.push(day); }
          foods[day].push(item);
          foodLines[day].push(line);
          return;
        }
        why.r = "";
        if (!readAll(cells, NUMBER_FIELDS)) { left.add(why.r); return; }
        var unitsHere = ownUnits(); // the row's or the set's own units, where they are not the send's
        if (cells.reps && number(cells.reps) === 0) cells.reps = ""; // 0 reps is no reps: a set of a time, or of nothing
        var seconds = secondsOf(cells);
        if (kind === "cardio") {
          if (entry.options.adjustment && /calorie adjustment/i.test(cells.exercise || "")) { left.state("The app's calorie adjustment, not exercise"); return; }
          var minutes = minutesOf(cells);
          if (!cells.exercise) { left.add("A cardio row with no exercise"); return; }
          if (minutes === "") { left.add("A cardio row with no time"); return; }
          var activity = named("cardio", cells.exercise, index);
          if (activity === LEFT) { left.state("Rows of an exercise you left out"); return; }
          var cardio = { kind: "cardio_entry", date: date, exercise: sentName("cardio", cells.exercise, activity), minutes: minutes };
          ["distance", "incline_pct", "speed", "avg_hr", "machine_kcal"].forEach(function (f) { if (cells[f]) cardio[f] = cells[f]; });
          if (spotterCardio(entry) && cells.estimated_kcal && cells.estimate_weight_kg) {
            cardio.estimated_kcal = cells.estimated_kcal;
            cardio.estimate_weight_kg = cells.estimate_weight_kg;
          } else if (spotterCardio(entry) && cells.estimated_kcal === "" && cells.estimate_weight_kg === "") {
            // both columns given and both blank: the exported entry had no estimate (logged before any weigh-in), and
            // both are sent empty so none is made for it (imports._kept_estimate)
            cardio.estimated_kcal = "";
            cardio.estimate_weight_kg = "";
          }
          var its = withTimes(detailsOf(entry, "cardio", "whole", raw, cells, onDay(date, number(minutes)), said), begunOf(cells.source_id), dayOf(date));
          putDetails(cardio, its.values);
          cells.keep = (cells.keep || []).concat(its.kept);
          tellKept(said, cells.keep);
          withKept(cardio, [cells.notes], keptOf(cells.keep), said);
          noteBefore(cardio, [cells.notes], keptOf(cells.before));
          if (cells.source_id) cardio.source = { id: entry.shape && entry.shape.prefix ? entry.shape.prefix + ":" + cells.source_id : cells.source_id };
          if (unitsHere) cardio.units = unitsHere;
          rows.push(cardio);
          rowFile.set(cardio, entry);
          rowLines.set(cardio, [line]);
          return;
        }
        // lift sets
        if (entry.options.warmups && (/warm/.test(norm(cells.set_type)) || /^(true|yes|y|1)$/i.test(cells.warmup || ""))) { left.state("Warm-up sets"); return; }
        if (!cells.exercise) { left.add("A set with no exercise"); return; }
        var times = 1;
        if (cells.sets) {
          // Bounded before any set is made (rule 5): a row stands for at most LIMITS.setsRow sets, and every file
          // together for LIMITS.sets, so no number in a file can hold the tab.
          times = number(cells.sets);
          if (times === null || times < 1 || Math.floor(times) !== times) { left.add("A number of sets that is not a whole number"); return; }
          if (times > LIMITS.setsRow) { left.add("A row of more than " + count(LIMITS.setsRow, "set", "sets")); return; }
        }
        if (setsMade + times > LIMITS.sets) { said.tooManySets = true; left.add("A set past the " + count(LIMITS.sets, "set", "sets") + " the page reads at once"); return; }
        var distance = cells.distance ? { distance: cells.distance } : cells.distance_m ? { distance_m: cells.distance_m } : null;
        if (!cells.weight && !cells.reps && !seconds && !distance) { left.add("An empty set"); return; }
        var ofSet = detailsOf(entry, "lift", "set", raw, cells, null, said);
        var ofWhole = session ? withTimes(session.whole, begunOf(cells.session), dayOf(date)) : detailsOf(entry, "lift", "whole", raw, cells, onDay(date), said);
        if (!cells.weight && !cells.reps && !timedLift(cells.exercise, cells)) {
          // a set of only a time or a distance, of no timed lift: cardio, with its distance, notes and every column
          // kept as a note (rule 4). A distance in metres is sent in km.
          var ride = named("cardio", cells.exercise, index);
          if (ride === LEFT) { left.state("Rows of an exercise you left out"); return; }
          var minutesDone = minutesOf(cells);
          // a row of several sets (its sets column) is one entry of them all: 3 sets of 5 minutes are 15 minutes, and
          // the distance of a set as many times over
          if (times > 1) {
            if (number(minutesDone) !== null) minutesDone = parseFloat((number(minutesDone) * times).toPrecision(12));
            ["distance", "distance_m"].forEach(function (f) { if (cells[f] && number(cells[f]) !== null) cells[f] = String(parseFloat((number(cells[f]) * times).toPrecision(12))); });
            said.summed++;
          }
          var done = { kind: "cardio_entry", date: date, exercise: sentName("cardio", cells.exercise, ride), minutes: minutesDone };
          var rideUnits = unitsHere && unitsHere.distance_unit ? { distance_unit: unitsHere.distance_unit } : null;
          if (cells.distance) done.distance = cells.distance;
          else if (cells.distance_m && number(cells.distance_m) !== null) {
            done.distance = String(turned(number(cells.distance_m), "m", BASE.distance_unit));
            rideUnits = call.distance_unit === BASE.distance_unit ? null : { distance_unit: BASE.distance_unit };
          }
          if (rideUnits && done.distance) done.units = rideUnits;
          // a cardio entry has no set: what the row says of one stays in its note (a mark of no says nothing). The start,
          // the length and the rest of the whole workout are not this entry's own, so none is sent with it, and it is said
          var ofSets = Object.keys(ofSet.values).map(function (name) { return ofSet.values[name]; }).filter(function (v) { return v.value !== false; });
          cells.keep = (cells.keep || []).concat(ofSets.map(function (v) { return [v.label, v.text]; }), ofSet.kept, ofWhole.kept);
          tellKept(said, cells.keep);
          if (Object.keys(ofWhole.values).length) said.rides++;
          withKept(done, [cells.notes], keptOf(cells.keep), said);
          noteBefore(done, [cells.notes], keptOf(cells.before));
          rows.push(done);
          rowFile.set(done, entry);
          rowLines.set(done, [line]);
          return;
        }
        setsMade += times;
        var exercise = named("lift", cells.exercise, index);
        if (exercise === LEFT) { left.state("Rows of an exercise you left out"); return; }
        var records = exercise === OWN ? ownRecords(cells.exercise) : recordsOf(exercise);
        var set = { exercise: sentName("lift", cells.exercise, exercise), weight: cells.weight || "0" };
        if (unitsHere) set.units = unitsHere;
        if (records === "reps") {
          if (!cells.reps) { left.add(cells.weight ? "A set with a weight and no reps" : "A set with no reps, of a lift that records reps"); return; }
          set.reps = cells.reps;
          if (seconds || distance) said.dropped++;
        } else if (records === "time") {
          if (!seconds) { left.add("A set with no time, of a lift that records a time"); return; }
          set.time_s = seconds;
          if (cells.reps || distance) said.dropped++;
        } else {
          if (!distance) { left.add("A set with no distance, of a lift that records a distance"); return; }
          Object.keys(distance).forEach(function (k) { set[k] = distance[k]; });
          if (seconds) set.time_s = seconds;
          if (cells.reps) said.dropped++;
        }
        if (!cells.weight) said.zero++;
        // sets of one workout on one date go together, whether their time is in a column of its own or in the date's
        // cell: which sets are one workout is told once every row is read (workoutsOf)
        var keptHere = (cells.keep || []).slice(); // a set type other than normal is kept too, never dropped unsaid
        if (cells.set_type && norm(cells.set_type) !== "normal") {
          cells.before.unshift([cells.typeLabel || "set_type", cells.set_type]);
          if (!typeSays(cells.set_type)) keptHere.unshift(cells.before[0]);
        }
        putDetails(set, ofSet.values);
        keptHere = keptHere.concat(ofSet.kept, ofWhole.kept);
        var stamp = parseDate(dateRaw, entry.format, entry.zone, true) || "";
        if (stamp.length <= 10 && ofWhole.values.start) stamp = ofWhole.values.start.value; // its time in a column of its own
        lifted.push({ workout: cells.workout || "", day: dayOf(date), date: date, whole: ofWhole.values, at: stamp.length > 10 ? Date.parse(stamp) : NaN,
          set: set, times: times, line: line, exercise: cells.exercise, keep: keptHere, before: cells.before, notes: notesText || "" });
      });
      workoutsOf(entry, lifted, said).forEach(function (workout) {
        // A session holds at most 60 sets, times counted: a longer workout goes in as several, as a long day of food does.
        // What is said of the whole of it goes on the first of them, as its notes do.
        var key = null, room = 0, made = 0, whole = wholeOf(workout.sets);
        workout.sets.forEach(function (x) { tellKept(said, x.keep); });
        workout.sets.forEach(function (x) {
          var kept = false, n = x.times;
          while (n > 0) {
            if (!room) {
              key = String(sessionOrder.length);
              sessions[key] = { kind: "lift_session", date: workout.date, sets: [], notes: made ? "" : workout.sets[0].notes };
              if (!made) putDetails(sessions[key], whole);
              if (!made && /^spotter:/.test(x.workout)) sessions[key].source = { id: "lift_session:" + x.workout.slice(8) };
              sessionOrder.push(key);
              keepers[key] = noteKeeper(); befores[key] = noteKeeper(); sessionLines[key] = []; sessionSets[key] = [];
              room = SESSION_SETS; made++; kept = false;
            }
            var part = Math.min(n, room);
            addSets(sessions[key].sets, x.set, part);
            sessionLines[key].push(x.line);
            sessionSets[key].push(part);
            if (!kept) { keepSet(keepers[key], x.exercise, x.keep); keepSet(befores[key], x.exercise, x.before); }
            kept = true; room -= part; n -= part;
          }
        });
        if (made > 1) said.over++;
      });
      sessionOrder.forEach(function (key) {
        var s = sessions[key], first = JSON.stringify(s.sets[0].units || null);
        if (first !== "null" && s.sets.every(function (x) { return JSON.stringify(x.units || null) === first; })) {
          s.units = s.sets[0].units; // one unit for every set: named once, on the session
          s.sets.forEach(function (x) { delete x.units; });
        }
        var texts = [s.notes];
        withKept(s, texts, keptText(keepers[key]), said);
        noteBefore(s, texts, keptText(befores[key]));
        if (!s.notes) delete s.notes;
        rows.push(s);
        rowFile.set(s, entry);
        rowLines.set(s, sessionLines[key]);
        rowSets.set(s, sessionSets[key]);
      });
      foodOrder.forEach(function (day) {
        for (var k = 0; k < foods[day].length; k += 30) {
          var eaten = { kind: "food_entry", date: day, entries: foods[day].slice(k, k + 30) };
          rows.push(eaten);
          rowFile.set(eaten, entry);
          rowLines.set(eaten, foodLines[day].slice(k, k + 30));
        }
      });
    });
    left.none();
    if (!state.source) rows.forEach(function (r) { delete r.source; }); // an id needs the app it came from
    if (said.zero) notes.push(count(said.zero, "set has", "sets have") + " no weight: each is sent at 0 kg, Spotter's own way to keep a set with no added weight. A set at 0 kg never counts as a weight lifted or a best.");
    // How the file was read, where a rule of the page's own decided it: said here, and sent, for the preview to say too
    var how = [];
    if (turnedWords(said)) how.push(turnedWords(said));
    if (said.rides) how.push(count(said.rides, "cardio entry comes", "cardio entries come") + " from a workout's sets: the workout's own start, length, effort and gear are not sent with " + (said.rides === 1 ? "it." : "them."));
    how = how.concat(notedWords(said));
    if (said.byTime) how.push("These sets name no workout, so the times of the sets tell them apart: the sets of one day are one workout, and a gap of more than " + GAP_HOURS + " hours starts another.");
    if (said.apart) how.push(count(said.apart, "day holds", "days hold") + " more than one workout, told apart by a gap of more than " + GAP_HOURS + " hours.");
    if (said.over) how.push(count(said.over, "workout has", "workouts have") + " more than " + SESSION_SETS + " sets, the most Spotter keeps in one session: every set is sent, in sessions of " + SESSION_SETS + " or fewer.");
    if (said.summed) how.push(count(said.summed, "row gives", "rows give") + " several sets of a timed activity: each is one entry with the time and distance of all its sets added up, so 3 sets of 5 minutes are 15 minutes.");
    notes = notes.concat(how);
    if (said.dropped) notes.push(count(said.dropped, "set carries", "sets carry") + " a number its Spotter lift does not record (reps, a time or a distance): each is sent without that number.");
    if (said.cut) notes.push(count(said.cut, "entry runs", "entries run") + " past 2,000 characters of notes with the columns kept as notes or a day's notes joined: " + count(said.cutChars, "character is", "characters are") + " cut from the end.");
    if (said.tooManySets) notes.push("These files hold more than " + count(LIMITS.sets, "set", "sets") + ": the page reads that many at once, and leaves the rest out. Split the file by date and import each part.");
    state.entries.forEach(function (e) {
      if (!(e.kind === "none" || (e.shape && e.shape.kind === "none")) && allLeftOut(e)) notes.push("Every column of " + e.table.name + " is left out: nothing of it is sent, and no mapping is saved for it.");
    });
    return { rows: rows, left: left, notes: notes, found: found, unchosen: unchosen, entryNames: entryNames, how: how, call: call, missing: Object.keys(missing), tooMany: tooMany };
  }

  // A set added to a session, times over: with the last item where it is the same set, 20 at most an item.
  function addSets(sets, set, times) {
    var last = sets[sets.length - 1];
    var alike = !!last && same(Object.assign({}, last, { times: undefined }), Object.assign({}, set, { times: undefined }));
    while (times > 0) {
      if (alike && (last.times || 1) < 20) {
        var more = Math.min(times, 20 - (last.times || 1));
        last.times = (last.times || 1) + more;
        times -= more;
      } else {
        var item = Object.assign({}, set), take = Math.min(times, 20);
        if (take > 1) item.times = take;
        sets.push(item);
        last = item; alike = true; times -= take;
      }
    }
  }

  // Which sets are one workout: the one rule, for a time in the date's cell and in a column of its own. Sets of one day
  // with the same workout name go together, whatever their times. With no name, the times say it: a gap of more than
  // GAP_HOURS between one set and the next starts another workout. So does it for a name beside a column of start times
  // (Hevy's start_time), where one name at two starts far apart is two workouts; an id (workout_id) is one workout
  // whatever its times. A set with no time goes with the set before it in the file.
  var SESSION_SETS = 60, GAP_HOURS = 3; // rules.SESSION_SETS
  function workoutsOf(entry, lifted, said) {
    function header(c) { return c < 0 || entry.table.headerless ? "" : inEnglish(entry.table.headers[c]) || norm(entry.table.headers[c]); }
    var starts = (entry.fields.indexOf("start") >= 0 || /^(workout[ _])?(start|started|start[ _]time|started[ _]at)$/.test(header(entry.fields.indexOf("date")))) &&
      !/(^|[ _])(id|number|no)$/.test(header(entry.fields.indexOf("workout")));
    var groups = Object.create(null), order = [], out = [];
    lifted.forEach(function (x) {
      var key = x.workout + "|" + x.day;
      if (!groups[key]) { groups[key] = []; order.push(key); }
      groups[key].push(x);
    });
    order.forEach(function (key) {
      var all = groups[key], timed = all.filter(function (x) { return !isNaN(x.at); }), named = all[0].workout !== "";
      var cuts = []; // the first time of each workout after the day's first
      if (!named || starts) {
        timed.slice().sort(function (a, b) { return a.at - b.at; }).forEach(function (x, k, list) {
          if (k && x.at - list[k - 1].at > GAP_HOURS * 3600000) cuts.push(x.at);
        });
        if (!named && timed.some(function (x) { return x.at !== timed[0].at; })) said.byTime = true;
        if (cuts.length) said.apart++;
      }
      var made = [], place = 0;
      all.forEach(function (x) {
        if (!isNaN(x.at)) place = cuts.filter(function (c) { return x.at >= c; }).length;
        if (!made[place]) { made[place] = { date: x.date, at: x.at, sets: [] }; out.push(made[place]); }
        var w = made[place];
        if (x.at < w.at) { w.at = x.at; w.date = x.date; } // a workout is dated by its first set
        w.sets.push(x);
      });
    });
    return out;
  }

  var rowFile = new WeakMap(); // each row made, to the file it came from
  // Each row made, to the file lines of the rows it is made of (G3): a session's sets, a day's food, one weigh-in or
  // one cardio entry. Sent beside rows as row_lines, so Spotter names a file line and counts file rows.
  var rowLines = new WeakMap();
  var rowSets = new WeakMap(); // each session made, to the sets each of its lines made, in the lines' order
  var RUNS_KEPT = 50; // runs one sent row's lines are sent in, at most (the frozen send)
  function runsOf(lines) { // [2, 3, 4, 7] as [[2, 4], [7, 7]], every run: a run never names a line not in it
    var sorted = lines.slice().sort(function (a, b) { return a - b; }), runs = [];
    sorted.forEach(function (n) {
      var last = runs[runs.length - 1];
      if (last && n <= last[1] + 1) last[1] = Math.max(last[1], n); else runs.push([n, n]);
    });
    return runs;
  }
  // The file lines of the rows a send holds, for its body: row_lines, each row's runs, the first 50; row_files, the
  // file each row came from, when they come from several (two files share line numbers); line_sets, the sets each line
  // of a session made, where that is not one a line or the session's lines pass 50 runs, so its count is the true one.
  function linesOf(rows) {
    var place = new Map(), sets = [], files = rows.map(function (r) {
      var e = rowFile.get(r);
      if (!place.has(e)) place.set(e, state.entries.indexOf(e));
      return place.get(e);
    });
    var out = { row_lines: rows.map(function (r, k) {
      var runs = runsOf(rowLines.get(r) || []), made = rowSets.get(r);
      if (made && (runs.length > RUNS_KEPT || made.some(function (n) { return n !== 1; }))) sets.push([k + 1, made]);
      return runs.slice(0, RUNS_KEPT);
    }) };
    if (place.size > 1) out.row_files = files;
    out.line_sets = sets;
    return out;
  }
  // A row's day as Spotter places it: a date, or a time with its zone moved to the person's zone (imports._date).
  function dayOf(date) {
    if (date.length <= 10 || !/(Z|[+-]\d{2}:\d{2})$/.test(date)) return date.slice(0, 10);
    var at = Date.parse(date);
    return isNaN(at) ? date.slice(0, 10) : new Date(wallOf(at)).toISOString().slice(0, 10);
  }

  // The unit kinds a send still needs: a number of a kind no unit names, neither the send's, its row's nor its set's.
  function needUnits(rows, call) {
    var need = {};
    function named(kind, a, b, c) { return !!((call && call[kind]) || (a && a[kind]) || (b && b[kind]) || (c && c[kind])); }
    rows.forEach(function (r) {
      if (r.kind === "bodyweight" && !named("weight_unit", r.units)) need.weight_unit = "weights";
      if (r.kind === "lift_session") r.sets.forEach(function (x) {
        if (x.weight !== "" && !named("weight_unit", r.units, x.units)) need.weight_unit = "weights";
        if (x.distance && !named("distance_unit", r.units, x.units)) need.distance_unit = "distances";
      });
      if (r.kind === "cardio_entry" && (r.distance || r.speed) && !named("distance_unit", r.units)) need.distance_unit = r.distance ? "distances" : "speeds";
      if (r.kind === "measurement" && LENGTHS.indexOf(r.measurement_kind) >= 0 && !named("length_unit", r.units)) need.length_unit = "body sizes";
    });
    return need;
  }

  var MAPPING_ROOM = 15000; // characters of a saved mapping's JSON: the server keeps at most 16,384 (import_v2)

  // A file's units as its mapping saves them: one for a group whose columns agree (weight_unit), else one a column
  // (weight_unit_3); 10 at most, as the server keeps (import_file._units_ok).
  function unitsSaved(e) {
    var units = {}, byGroup = Object.create(null);
    slotsOf(e).forEach(function (s) {
      var v = unitAt(e, s.group, s.col);
      if (v) (byGroup[s.group] = byGroup[s.group] || []).push([s.col, v]);
    });
    Object.keys(byGroup).forEach(function (g) {
      var all = byGroup[g];
      if (all.every(function (x) { return x[1] === all[0][1]; })) units[g] = all[0][1];
      else all.forEach(function (x) { units[g + "_" + x[0]] = x[1]; });
    });
    var keys = Object.keys(units);
    keys.slice(10).forEach(function (k) { delete units[k]; });
    return units;
  }

  // The names a saved mapping cannot hold (past 300, or past its room) are not saved, and said (namesUnsaved): the
  // list it returns carries chosen (every name chosen) and saved (those kept).
  function mappings(entryNames) {
    var chosenCount = 0, savedCount = 0;
    var out = state.entries.map(function (e, index) { return [e, index]; }).filter(function (p) {
      // A file left out, or left unmapped, saves no mapping (the owner's ruling, 2026-12-20)
      // and a file whose every column is left out saves none (rule 7)
      return p[0].remember && !leftOutFile(p[0]) && !p[0].guessedNone;
    }).map(function (p) {
      var e = p[0], index = p[1], units = unitsSaved(e);
      var options = {};
      Object.keys(e.options).forEach(function (k) { options[k] = k === "ranges" ? String(e.options[k]) : !!e.options[k]; });
      delete options.noted;
      if (notedSaved(e)) options.noted = notedSaved(e);
      // A file with no header row is saved by its columns' places and kinds, never by a value of its first line
      // (rule 7): its saved headers are its signature ("Column 1: a date"), and its units are not saved.
      var mapping = { headers: e.table.headerless ? e.table.signature : e.table.headers, shape: e.shape ? e.shape.id : "mapped", kind: e.kind,
        fields: e.fields, zone: e.zone, units: e.table.headerless ? {} : units, options: options };
      if (e.format && !e.table.headerless) mapping.date_format = e.format;
      // names in objects with no prototype: a name such as __proto__ or constructor is a name like any other (rule 6)
      var names = { lift: Object.create(null), cardio: Object.create(null) }, pairs = [];
      ["lift", "cardio"].forEach(function (list) {
        Object.keys(entryNames ? entryNames[index][list] : {}).forEach(function (name) {
          var chosen = sentName(list, name, state.names[list][name]); // kept as own: saved as the exercise it makes
          var exact = readName(name, list).how === "exact";
          if (chosen && (!exact || chosen !== name) && name.length <= 120) pairs.push([list, name, chosen]);
        });
      });
      chosenCount += pairs.length;
      pairs = pairs.slice(0, 300);
      pairs.forEach(function (x) { names[x[0]][x[1]] = x[2]; });
      mapping.names = names;
      while (JSON.stringify(mapping).length > MAPPING_ROOM && pairs.length) { // what does not fit is not saved
        var x = pairs.pop();
        delete names[x[0]][x[1]];
      }
      savedCount += pairs.length;
      return mapping;
    }).slice(0, 20);
    out.chosen = chosenCount;
    out.saved = savedCount;
    return out;
  }
  function namesUnsaved(entryNames) { // what the page says when a saved mapping cannot hold every name chosen
    var made = mappings(entryNames);
    if (made.saved >= made.chosen) return "";
    return "Of the " + count(made.chosen, "name", "names") + " you chose for this file, " + count(made.saved, "is", "are") +
      " saved with its mapping, the most it has room for. The other " + count(made.chosen - made.saved, "is", "are") +
      " not saved with this mapping: this import uses every choice, and the next file of these columns asks about " +
      (made.chosen - made.saved === 1 ? "that name" : "those names") + " again.";
  }

  // Stage 9, P5: each file no known signature recognised, that the person mapped and whose rows this send holds: its
  // kind (CSV or JSON), its column names and the field each was given, so Spotter can count which unknown exports
  // people bring. Never a value, a file name or a row. Pasted rows are no file: none is sent for them. A file left out
  // or left unmapped (a followers list, a profile file) is never one (the owner's ruling, 2026-12-20), and a file with
  // no header row never is: it has no column names. rows null: every mapped file.
  function shapesOf(rows) {
    if (state.pasted) return [];
    var sent = new Set();
    (rows || []).forEach(function (r) { if (rowFile.has(r)) sent.add(rowFile.get(r)); });
    return state.entries.filter(function (e) {
      return !e.shape && !e.table.headerless && !leftOutFile(e) && (rows === null || sent.has(e)) && (e.table.format === "csv" || e.table.format === "json");
    }).slice(0, 20).map(function (e) {
      var shape = { file_kind: e.table.format, headers: e.table.headers, kind: e.kind, fields: e.fields };
      if (e.format) shape.date_format = e.format;
      return shape;
    });
  }

  function bodyOf(rows, left, entryNames, kept, how) {
    var units = {};
    Object.keys(state.call || {}).forEach(function (u) { if (state.call[u]) units[u] = state.call[u]; });
    var body = { rows: rows, units: units, source: state.source, left_out: left.list(), mappings: mappings(entryNames) };
    if (how && how.length) body.read_as = how;
    // where the rows were (G2, G3): the lines of each reason's rows left out, and of the rows each sent row is made of
    var where = left.lines();
    if (where.length) body.left_lines = where;
    if (rows.length) Object.assign(body, linesOf(rows));
    var unknown = shapesOf(rows);
    if (unknown.length) body.shapes = unknown;
    if (kept && kept.own.length) body.own = kept.own;
    if (kept && kept.aliases.length) body.aliases = kept.aliases;
    var cut = []; // the rows and the foods whose note was cut: a food carries its own
    rows.forEach(function (r) { (r.entries || [r]).forEach(function (x) { if (cutOf.has(x)) cut.push(x); }); });
    if (cut.length) body.notes_cut = { entries: cut.length, characters: cut.reduce(function (n, r) { return n + cutOf.get(r); }, 0) };
    return body;
  }

  function preview() {
    if (sending) return; // a second click while the first send is on its way stages nothing more
    fail("");
    var built = build(), rows = built.rows;
    if (built.tooMany) { fail(tooManyWords()); return; }
    var troubles = [];
    state.entries.forEach(function (e) { troubles = troubles.concat(mappingTroubles(e)); });
    if (troubles.length) { fail(troubles[0]); return; }
    var unsure = state.entries.filter(function (e) { return e.suggested && !e.confirmed && !leftOutFile(e); });
    if (unsure.length) { fail("Check the columns of " + unsure.map(function (e) { return e.table.name; }).join(", ") + ", filled in from a saved mapping, and tick that they are right first."); return; }
    var guessed = state.entries.filter(function (e) { return e.words && !e.wordsOk && !leftOutFile(e); });
    if (guessed.length) { fail("Check the columns of " + guessed.map(function (e) { return e.table.name; }).join(", ") + ", guessed from their names in another language, and tick that they are right first."); return; }
    var questions = state.entries.map(function (e) { return leftOutFile(e) ? null : { e: e, asked: numberAsk(e) }; }).filter(function (x) { return x && x.asked && !x.e.numbers; });
    if (questions.length) {
      var q = questions[0], ex = q.asked.reading.example;
      fail("Say what " + ex + " in " + labelOf(q.e.table, q.asked.col) + " of " + q.e.table.name + " is first: " + groupedValue(ex) + " or " + pointValue(ex) + ".");
      return;
    }
    var jumping = [];
    state.entries.forEach(function (e) {
      if (leftOutFile(e)) return;
      Object.keys(e.jumps || {}).forEach(function (col) { if (!e.jumpChoice[col]) jumping.push({ e: e, jump: e.jumps[col] }); });
    });
    if (jumping.length) {
      var j = jumping[0];
      fail("Choose the unit of " + (j.jump.rows.length === 1 ? "row " : "rows ") + rowWords(j.e.table, j.jump.rows) + " of " + j.e.table.name + " first: they look like another unit.");
      return;
    }
    if (built.unchosen.length) { fail("Choose a Spotter exercise for each name, or leave its rows out: " + built.unchosen.slice(0, 5).join(", ") + "."); return; }
    var unformatted = state.entries.filter(function (e) { return !leftOutFile(e) && !e.format && dateColOf(e.fields) >= 0; });
    if (unformatted.length) { fail("Choose how the dates of " + unformatted.map(function (e) { return e.table.name; }).join(", ") + " are written first."); return; }
    var kept = namesKept(built.found);
    // An archive of only the person's own exercises and names has no row: it is sent with none, and its preview
    // brings them back (rule 8). Anything else with no row says why.
    if (!rows.length && !(kept.own.length || kept.aliases.length)) {
      // what the page said beside each file about a column it left out (a unit Spotter does not take) comes with it
      var asks = [];
      state.entries.forEach(function (e) { (e.asks || []).forEach(function (a) { if (e.fields[a.col] === "skip" && asks.indexOf(a.text) < 0) asks.push(a.text); }); });
      fail([nothingMade(built.left)].concat(asks.slice(0, 2)).join(" "));
      return;
    }
    var need = needUnits(rows, built.call), missing = Object.keys(need).map(function (u) { return need[u]; });
    built.missing.forEach(function (g) { if (missing.indexOf(GROUP_WORDS[g]) < 0) missing.push(GROUP_WORDS[g]); });
    if (missing.length) { fail("Choose the unit of the " + missing.join(" and the ") + " first."); return; }
    state.call = built.call;
    var unplaced = distinct(["food"], "meal").filter(function (m) { return !own(MEALS, norm(m)) && norm(m) !== "total" && !state.meals[m]; });
    if (unplaced.length) { fail("Say where each meal goes first: " + unplaced.slice(0, 5).join(", ") + "."); return; }
    var whole = JSON.stringify(bodyOf(rows, built.left, built.entryNames, kept, built.how));
    var bytes = utf8Length(whole);
    if (bytes > LIMITS.rowsBytes) { fail(tooLargeWords(bytes)); return; }
    if (rows.length > LIMITS.sendRows) { fail("This file holds " + count(rows.length, "row", "rows") + " to send. Spotter takes up to " + count(LIMITS.sendRows, "row", "rows") + " in one import. Nothing was sent."); return; }
    var items = itemsOf(rows);
    if (items > LIMITS.sendItems) { fail("This file holds " + count(items, "set or food entry", "sets and food entries") + ". Spotter takes up to " + count(LIMITS.sendItems, "set or food entry", "sets and food entries") + " in one import. Nothing was sent."); return; }
    send(whole);
  }

  // A send past 8 MiB of rows, refused here before anything is sent, in the server's own words
  // (import_file.too_large_words): its size in MiB to one place, rounded up so it never reads as the limit itself.
  function tooLargeWords(bytes) {
    var mib = Math.ceil(bytes * 10 / (1024 * 1024)) / 10;
    return "This file holds " + mib.toFixed(1) + " MiB of rows. Spotter takes up to " + Math.round(LIMITS.rowsBytes / (1024 * 1024)) + " MiB in one import, about 150,000 entries. Nothing was sent.";
  }

  function itemsOf(rows) {
    var n = 0;
    rows.forEach(function (r) {
      (r.sets || []).forEach(function (x) { n += x.times || 1; });
      n += (r.entries || []).length;
    });
    return n;
  }

  // One send at a time: Preview waits while it is on its way, so a double click stages one batch. Coming back to the page (the browser's back button) lets the person send again.
  var sending = false;
  function send(json) {
    if (sending) return;
    sending = true;
    Array.prototype.forEach.call(mapCard.querySelectorAll("#import-go"), function (b) { b.disabled = true; });
    document.getElementById("import-rows").value = json;
    say("Sending the rows for a preview. Nothing is saved yet.");
    sendForm.submit();
  }
  window.addEventListener("pageshow", function () {
    sending = false;
    Array.prototype.forEach.call(mapCard.querySelectorAll("#import-go"), function (b) { b.disabled = false; });
  });

  // ------------------------------------------------------------ the way in

  // Each pick starts afresh (rule 9): what the last file drew is cleared, and a slower read of an earlier pick never
  // draws over a later one (its generation is no longer the page's).
  var generation = 0;
  function clearAll() {
    generation++;
    state = null;
    mapCard.textContent = "";
    mapCard.hidden = true;
    fail("");
  }
  function take(file) {
    clearAll();
    var mine = generation, alive = function () { return mine === generation; };
    say("Reading " + file.name + " on this device.");
    readFile(file, alive).then(function (found) {
      if (!alive()) return;
      shapesFound(found);
      var newer = formatProblem(found);
      if (newer) { say(""); fail(newer); return; }
      unescapeSpotter(found);
      var encodings = found.tables.map(function (t) { return t.encoding; }).filter(function (x, k, all) { return x && x !== "UTF-8" && all.indexOf(x) === k; });
      say("Read " + file.name + (encodings.length ? " as " + encodings.join(" and ") + " text" : "") + ": " + count(found.tables.length, "file", "files") + " inside. Nothing has been sent.");
      prepare(found);
      mapCard.scrollIntoView({ block: "start" });
    }, function (e) {
      if (!alive()) return;
      say("");
      fail(e instanceof Problem ? e.message : "This file cannot be read, and nothing was sent. Spotter reads CSV and JSON files, and zips of them.");
    });
  }

  picker.addEventListener("change", function () {
    var file = picker.files && picker.files[0];
    picker.value = ""; // the same file can be picked again, and nothing of it stays in the picker
    if (file) take(file);
  });
  ["dragenter", "dragover"].forEach(function (name) {
    drop.addEventListener(name, function (e) { e.preventDefault(); drop.classList.add("is-over"); });
  });
  ["dragleave", "drop"].forEach(function (name) {
    drop.addEventListener(name, function () { drop.classList.remove("is-over"); });
  });
  drop.addEventListener("drop", function (e) {
    e.preventDefault();
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) take(e.dataTransfer.files[0]);
  });
  if (pasteForm) pasteForm.addEventListener("submit", function (e) {
    e.preventDefault();
    clearAll();
    var text = document.getElementById("pasted").value;
    if (!text.trim()) { fail("Paste rows first."); return; }
    try {
      var pasted = { tables: [parseDelimited(text, "Pasted rows", { cells: 0, expanded: 0 })], notImported: [], passed: [], pasted: true, zip: false };
      pasted.tables.forEach(function (t) { t.short = t.name; t.path = t.name; t.folder = ""; });
      shapesFound(pasted);
      prepare(pasted);
      mapCard.scrollIntoView({ block: "start" });
    } catch (err) { fail(err instanceof Problem ? err.message : "Those rows could not be read."); }
  });
})();
