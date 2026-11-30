// src/App.jsx

import { useState, useEffect, useCallback, useRef } from "react";
import { createPortal } from "react-dom";
import "./App.css";
import LLMConfigPage from "./LLMConfigPage.jsx";

// Backend URL can be overridden in .env with VITE_API_BASE_URL.
const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function apiRequest(path, { token, ...options } = {}) {
  const headers = { Accept: "application/json", ...(options.body ? { "Content-Type": "application/json" } : {}), ...options.headers };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, { ...options, headers });
  } catch {
    throw new Error(`Cannot reach the backend at ${API_BASE_URL}. Check that FastAPI is running and CORS allows the frontend origin.`);
  }
  const contentType = response.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) {
    const detail = typeof data === "object" && data !== null ? (data.detail || data.message) : data;
    throw new Error(detail ? (typeof detail === "string" ? detail : JSON.stringify(detail)) : `Request failed (${response.status}).`);
  }
  return data;
}

function makeSession(user, token) {
  const rawRole = String(user.role || "user").toLowerCase();
  return {
    token,
    username: user.username || user.email || user.sub || "User",
    role: ["org_admin", "admin", "organization_admin"].includes(rawRole) ? "Admin" : "User",
    orgName: user.organization_name || user.org_name || "Your organization",
    orgId: user.organization_id || "",
    userId: user.user_id || user.id || 0,
  };
}

const NAV_ITEMS = [
  { id: "skills",     label: "Skills",               adminOnly: false },
  { id: "unresolved", label: "Unresolved Skills",    adminOnly: true  },
  { id: "normalize",  label: "Normalize Skill",      adminOnly: false }, // NEW
  { id: "output",     label: "Normalization Output", adminOnly: false },
  { id: "users",      label: "User Management",      adminOnly: true  },
  { id: "llm-config", label: "LLM Configuration",   adminOnly: true  },
];

const PAGE_SIZE = 25;

// ══════════════════════════════════════════════════════════════════════════════
// SHARED COMPONENTS
// ══════════════════════════════════════════════════════════════════════════════

function Paginator({ page, total, pageSize, onPrev, onNext }) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end   = Math.min(page * pageSize, total);
  return (
    <div className="paginator">
      <span className="paginator-info">{total === 0 ? "0 results" : `${start}–${end} of ${total.toLocaleString()}`}</span>
      <div className="paginator-controls">
        <button className="paginator-btn" onClick={onPrev} disabled={page <= 1} aria-label="Previous page">← Prev</button>
        <span className="paginator-page">Page {page} of {totalPages}</span>
        <button className="paginator-btn" onClick={onNext} disabled={page >= totalPages} aria-label="Next page">Next →</button>
      </div>
    </div>
  );
}

function SearchBar({ id, value, onChange, placeholder, label }) {
  return (
    <div className="toolbar-search">
      <svg className="toolbar-search-icon" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" />
      </svg>
      <input id={id} type="search" className="toolbar-input" placeholder={placeholder} value={value} onChange={(e) => onChange(e.target.value)} aria-label={label} />
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// ALIAS POPOVER COMPONENT
// ══════════════════════════════════════════════════════════════════════════════

/**
 * AliasPopover — displays a "View Aliases" button that opens a portal-based
 * popover listing all aliases as individual chip tags.
 *
 * The popover is rendered into document.body via a React portal so it is never
 * clipped by parent containers with overflow: auto | hidden | scroll.
 * Position is calculated from the trigger button's bounding rect and the popover
 * automatically flips above the button when there is not enough space below.
 *
 * Props:
 *   aliases   {string[]}  — list of alias display names from the API
 *   skillName {string}    — the canonical skill name (used in aria-label)
 */
function AliasPopover({ aliases, skillName }) {
  const [open, setOpen]   = useState(false);
  const [pos, setPos]     = useState({ top: 0, left: 0, flipUp: false });
  const btnRef            = useRef(null);
  const popoverRef        = useRef(null);

  const count = Array.isArray(aliases) ? aliases.length : 0;

  // ── Recalculate popover position from the trigger button ──────────────────
  const reposition = useCallback(() => {
    if (!btnRef.current) return;
    const rect      = btnRef.current.getBoundingClientRect();
    const vpH       = window.innerHeight;
    const popH      = popoverRef.current?.offsetHeight ?? 300;
    const GAP       = 6;
    const spaceBelow = vpH - rect.bottom - GAP;
    const flipUp     = spaceBelow < popH && rect.top > popH + GAP;

    setPos({
      top:    flipUp ? rect.top  + window.scrollY - popH - GAP
                     : rect.bottom + window.scrollY + GAP,
      left:   Math.min(
        rect.left + window.scrollX,
        window.innerWidth + window.scrollX - 360 - 16   // keep within viewport
      ),
      flipUp,
    });
  }, []);

  // Reposition whenever popover opens or the window/document scrolls/resizes.
  useEffect(() => {
    if (!open) return;
    reposition();
    window.addEventListener("scroll",  reposition, true);
    window.addEventListener("resize",  reposition);
    return () => {
      window.removeEventListener("scroll",  reposition, true);
      window.removeEventListener("resize",  reposition);
    };
  }, [open, reposition]);

  // After portal renders, run a second reposition pass with actual heights.
  useEffect(() => {
    if (open) reposition();
  }, [open, reposition]);

  // ── Close on click outside both trigger and popover ───────────────────────
  useEffect(() => {
    if (!open) return;
    function handleOutside(e) {
      if (
        btnRef.current    && !btnRef.current.contains(e.target) &&
        popoverRef.current && !popoverRef.current.contains(e.target)
      ) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open]);

  // ── Close on Escape ───────────────────────────────────────────────────────
  useEffect(() => {
    if (!open) return;
    function handleKey(e) { if (e.key === "Escape") setOpen(false); }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  // ── Render ────────────────────────────────────────────────────────────────
  const popoverPanel = open && createPortal(
    <div
      ref={popoverRef}
      className="alias-popover"
      role="dialog"
      aria-label={`Aliases for ${skillName}`}
      style={{ position: "absolute", top: pos.top, left: pos.left }}
    >
      <div className="alias-popover-header">
        <span className="alias-popover-title">
          Aliases
          <span className="alias-popover-count">{count}</span>
        </span>
        <button className="alias-popover-close" onClick={() => setOpen(false)} aria-label="Close aliases">✕</button>
      </div>
      <div className="alias-popover-body">
        {count === 0 ? (
          <p className="alias-popover-empty">No aliases registered for this skill.</p>
        ) : (
          <div className="alias-chip-list">
            {aliases.map((alias, i) => (
              <span key={i} className="alias-chip">{alias}</span>
            ))}
          </div>
        )}
      </div>
    </div>,
    document.body
  );

  if (count === 0) {
    return <span className="cell-empty">—</span>;
  }

  return (
    <>
      <button
        ref={btnRef}
        className="alias-view-btn"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label={`View aliases for ${skillName}`}
        title={`${count} alias${count !== 1 ? "es" : ""}`}
      >
        {/* Eye icon — communicates "view" */}
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/>
          <circle cx="12" cy="12" r="3"/>
        </svg>
        View Aliases
      </button>
      {popoverPanel}
    </>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// EXCEL EXPORT HELPERS
// ══════════════════════════════════════════════════════════════════════════════

/**
 * Generate a genuine OOXML .xlsx file and trigger a browser download.
 * Uses only browser-native APIs — no npm packages required.
 *
 * @param {string[][]} rows   - 2-D array of cell values (strings)
 * @param {string[]}   headers - Column header labels
 * @param {string}     filename - Base filename (date appended automatically)
 */
function exportXlsx(rows, headers, filename) {
  // ── Helpers ────────────────────────────────────────────────────────────────
  function xmlEsc(v) {
    return String(v ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;")
      // Strip characters illegal in XML 1.0
      .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g, "");
  }

  // Column letter helper (A, B, …, Z, AA, AB, …)
  function colLetter(n) {
    let s = "";
    while (n > 0) { n--; s = String.fromCharCode(65 + (n % 26)) + s; n = Math.floor(n / 26); }
    return s;
  }

  // Build a shared-strings table so cell values reference an index.
  // This keeps the worksheet XML lean and handles long strings correctly.
  const strIndex = new Map();
  const sharedStrings = [];
  function si(v) {
    const s = String(v ?? "");
    if (!strIndex.has(s)) { strIndex.set(s, sharedStrings.length); sharedStrings.push(s); }
    return strIndex.get(s);
  }

  // ── Build worksheet rows ───────────────────────────────────────────────────
  const allRows = [headers, ...rows];
  const rowXmls = allRows.map((row, ri) => {
    const r = ri + 1;
    const cells = row.map((val, ci) => {
      const col = colLetter(ci + 1);
      const ref = `${col}${r}`;
      const idx = si(val);
      // s="1" → bold style (header row only, row index 0)
      return ri === 0
        ? `<c r="${ref}" t="s" s="1"><v>${idx}</v></c>`
        : `<c r="${ref}" t="s"><v>${idx}</v></c>`;
    });
    return `<row r="${r}">${cells.join("")}</row>`;
  });

  // ── OOXML file parts ───────────────────────────────────────────────────────
  const sharedStringsXml = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"`,
    ` count="${sharedStrings.length}" uniqueCount="${sharedStrings.length}">`,
    ...sharedStrings.map(s => `<si><t xml:space="preserve">${xmlEsc(s)}</t></si>`),
    `</sst>`,
  ].join("");

  const worksheetXml = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"`,
    ` xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">`,
    `<sheetData>`,
    ...rowXmls,
    `</sheetData>`,
    `</worksheet>`,
  ].join("");

  const stylesXml = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">`,
    `<fonts count="2">`,
    `<font><sz val="11"/><name val="Calibri"/></font>`,
    `<font><b/><sz val="11"/><name val="Calibri"/></font>`,
    `</fonts>`,
    `<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>`,
    `<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>`,
    `<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>`,
    `<cellXfs count="2">`,
    `<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>`,
    `<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0"/>`,
    `</cellXfs>`,
    `</styleSheet>`,
  ].join("");

  const workbookXml = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"`,
    ` xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">`,
    `<sheets><sheet name="Catalog" sheetId="1" r:id="rId1"/></sheets>`,
    `</workbook>`,
  ].join("");

  const workbookRels = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">`,
    `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>`,
    `<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>`,
    `<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>`,
    `</Relationships>`,
  ].join("");

  const rootRels = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">`,
    `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>`,
    `</Relationships>`,
  ].join("");

  const contentTypes = [
    `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>`,
    `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">`,
    `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>`,
    `<Default Extension="xml" ContentType="application/xml"/>`,
    `<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>`,
    `<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>`,
    `<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>`,
    `<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>`,
    `</Types>`,
  ].join("");

  // ── Build .xlsx (ZIP) manually using a minimal ZIP writer ──────────────────
  // A .xlsx file is a ZIP archive. We write it as a sequence of local file
  // headers + compressed(stored) file data, then the central directory.
  const enc = new TextEncoder();

  function toBytes(str) { return enc.encode(str); }

  function u32le(n) {
    const b = new Uint8Array(4);
    b[0] = n & 0xff; b[1] = (n >> 8) & 0xff;
    b[2] = (n >> 16) & 0xff; b[3] = (n >> 24) & 0xff;
    return b;
  }
  function u16le(n) {
    const b = new Uint8Array(2);
    b[0] = n & 0xff; b[1] = (n >> 8) & 0xff;
    return b;
  }

  function crc32(data) {
    let crc = 0xFFFFFFFF;
    const table = crc32.table || (crc32.table = (() => {
      const t = new Uint32Array(256);
      for (let i = 0; i < 256; i++) {
        let c = i;
        for (let j = 0; j < 8; j++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
        t[i] = c;
      }
      return t;
    })());
    for (let i = 0; i < data.length; i++) crc = table[(crc ^ data[i]) & 0xff] ^ (crc >>> 8);
    return (crc ^ 0xFFFFFFFF) >>> 0;
  }

  function concat(...arrays) {
    const total = arrays.reduce((s, a) => s + a.length, 0);
    const out = new Uint8Array(total);
    let off = 0;
    for (const a of arrays) { out.set(a, off); off += a.length; }
    return out;
  }

  const files = [
    { name: "[Content_Types].xml",              data: toBytes(contentTypes)    },
    { name: "_rels/.rels",                       data: toBytes(rootRels)        },
    { name: "xl/workbook.xml",                   data: toBytes(workbookXml)     },
    { name: "xl/_rels/workbook.xml.rels",        data: toBytes(workbookRels)    },
    { name: "xl/worksheets/sheet1.xml",          data: toBytes(worksheetXml)    },
    { name: "xl/sharedStrings.xml",              data: toBytes(sharedStringsXml)},
    { name: "xl/styles.xml",                     data: toBytes(stylesXml)       },
  ];

  const localHeaders = [];
  const centralHeaders = [];
  let offset = 0;

  for (const f of files) {
    const nameBytes = toBytes(f.name);
    const crc = crc32(f.data);
    const size = f.data.length;

    // Local file header (method=0 STORED)
    const lh = concat(
      new Uint8Array([0x50,0x4B,0x03,0x04]), // signature
      u16le(20),          // version needed
      u16le(0),           // flags
      u16le(0),           // compression STORED
      u16le(0), u16le(0), // mod time/date
      u32le(crc),
      u32le(size),        // compressed size
      u32le(size),        // uncompressed size
      u16le(nameBytes.length),
      u16le(0),           // extra length
      nameBytes,
    );

    localHeaders.push(concat(lh, f.data));

    // Central directory header
    const cd = concat(
      new Uint8Array([0x50,0x4B,0x01,0x02]), // signature
      u16le(20),          // version made by
      u16le(20),          // version needed
      u16le(0),           // flags
      u16le(0),           // STORED
      u16le(0), u16le(0), // mod time/date
      u32le(crc),
      u32le(size),
      u32le(size),
      u16le(nameBytes.length),
      u16le(0),           // extra
      u16le(0),           // comment
      u16le(0),           // disk start
      u16le(0),           // internal attr
      u32le(0),           // external attr
      u32le(offset),      // local header offset
      nameBytes,
    );

    centralHeaders.push(cd);
    offset += lh.length + f.data.length;
  }

  const centralDir = concat(...centralHeaders);
  const eocd = concat(
    new Uint8Array([0x50,0x4B,0x05,0x06]), // end-of-central-dir signature
    u16le(0), u16le(0),                    // disk numbers
    u16le(files.length), u16le(files.length),
    u32le(centralDir.length),
    u32le(offset),
    u16le(0),                              // comment length
  );

  const zipBytes = concat(...localHeaders, centralDir, eocd);

  // ── Trigger download ───────────────────────────────────────────────────────
  const blob = new Blob([zipBytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement("a");
  a.href     = url;
  a.download = `${filename}-${new Date().toISOString().slice(0, 10)}.xlsx`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}

// ══════════════════════════════════════════════════════════════════════════════
// CATALOG PAGE
// ══════════════════════════════════════════════════════════════════════════════
async function fetchCatalog({ search, category, page, token }) {
  const params = new URLSearchParams();
  if (search)   params.set("q", search);
  if (category) params.set("category", category);
  params.set("page",  String(page));
  params.set("limit", String(PAGE_SIZE));
  return apiRequest(`/api/v1/catalog?${params.toString()}`, { token });
}

function CatalogPage({ session }) {
  const [search, setSearch]     = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage]         = useState(1);
  const [items, setItems]       = useState([]);
  const [total, setTotal]       = useState(0);
  const [categories, setCategories] = useState([]);
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState(null);
  const [debouncedSearch, setDebouncedSearch] = useState(search);

  useEffect(() => { const t = setTimeout(() => setDebouncedSearch(search), 400); return () => clearTimeout(t); }, [search]);
  useEffect(() => { setPage(1); }, [debouncedSearch, category]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data = await fetchCatalog({ search: debouncedSearch, category, page, token: session.token });
      setItems(data.items ?? []); setTotal(data.total ?? 0);
      if (categories.length === 0 && data.categories) setCategories(data.categories);
    } catch (err) { setError(err.message || "An unexpected error occurred."); setItems([]); setTotal(0); }
    finally { setLoading(false); }
  }, [debouncedSearch, category, page]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  return (
    <div className="page">
      <div className="page-header"><div><h1 className="page-title">Main Catalog</h1><p className="page-subtitle">Shared catalogue of standardised skills.&ensp;{!loading && !error && <strong>{total.toLocaleString()} skills</strong>}</p></div></div>
      <div className="toolbar">
        <SearchBar id="catalog-search" value={search} onChange={setSearch} placeholder="Search skills…" label="Search the skill catalog" />
        <div className="toolbar-filter">
          <label htmlFor="catalog-category" className="sr-only">Filter by category</label>
          <select id="catalog-category" className="toolbar-select" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            {categories.map((cat) => <option key={cat} value={cat}>{cat}</option>)}
          </select>
        </div>
      </div>
      {loading && <div className="state-loading" aria-live="polite"><span className="spinner" aria-hidden="true" />Loading skills…</div>}
      {!loading && error && <div className="state-error" role="alert"><strong>Could not load catalog.</strong><p>{error}</p><button className="retry-btn" onClick={load}>Try again</button></div>}
      {!loading && !error && (
        <>
          {items.length === 0
            ? <div className="table-empty"><p>No skills matched your search.</p></div>
            : (
              <div className="table-wrapper">
                <table className="data-table" aria-label="Skill catalog">
                  <thead><tr><th scope="col">Normalized Skill</th><th scope="col">Category</th><th scope="col">Description</th><th scope="col">Aliases</th></tr></thead>
                  <tbody>
                    {items.map((item) => (
                      <tr key={item.id}>
                        <td className="cell-skill">{item.normalizedSkill}</td>
                        <td><span className="category-tag">{item.category}</span></td>
                        <td className="cell-description">{item.description}</td>
                        <td className="cell-aliases">
                          <AliasPopover aliases={item.aliases ?? []} skillName={item.normalizedSkill} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }
          <div className="catalog-footer"><Paginator page={page} total={total} pageSize={PAGE_SIZE} onPrev={() => setPage((p) => p - 1)} onNext={() => setPage((p) => p + 1)} />{total > 0 && <CatalogExportButton search={debouncedSearch} category={category} total={total} token={session.token} />}</div>
        </>
      )}
    </div>
  );
}


// ── Catalog Excel export button (fetches up to 10,000 matching records) ───────
const EXPORT_LIMIT = 10000;

function CatalogExportButton({ search, category, total, token }) {
  const [exporting, setExporting]     = useState(false);
  const [exportError, setExportError] = useState(null);
  const [limitWarning, setLimitWarning] = useState(false);

  async function handleExcelExport() {
    setExporting(true); setExportError(null); setLimitWarning(false);
    try {
      const fetchCount = Math.min(total, EXPORT_LIMIT);
      const truncated  = total > EXPORT_LIMIT;

      const params = new URLSearchParams();
      if (search)   params.set("q", search);
      if (category) params.set("category", category);
      params.set("page",  "1");
      params.set("limit", String(fetchCount));

      const data = await apiRequest(`/api/v1/catalog?${params.toString()}`, { token });
      const items = data.items ?? [];

      const headers = ["ID", "Normalized Skill", "Category", "Description"];
      const rows = items.map((item) => [
        String(item.id          ?? ""),
        item.normalizedSkill    ?? "",
        item.category           ?? "",
        item.description        ?? "",
      ]);

      exportXlsx(rows, headers, "skill-catalog");

      if (truncated) setLimitWarning(true);
    } catch (err) {
      setExportError(err.message || "Export failed.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="export-group">
      <button
        className="btn-secondary btn-export"
        onClick={handleExcelExport}
        disabled={exporting || total === 0}
        aria-label="Export catalog to Excel"
      >
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
          <polyline points="7 10 12 15 17 10"/>
          <line x1="12" y1="15" x2="12" y2="3"/>
        </svg>
        {exporting ? "Exporting…" : `Export Excel${total > EXPORT_LIMIT ? ` (first ${EXPORT_LIMIT.toLocaleString()})` : ""}`}
      </button>
      {limitWarning && (
        <span className="export-warning" role="status">
          Only the first {EXPORT_LIMIT.toLocaleString()} of {total.toLocaleString()} records were exported. Narrow your filters to export all results.
        </span>
      )}
      {exportError && <span className="export-error" role="alert">{exportError}</span>}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// ORGANIZATION SKILLS PAGE
// ══════════════════════════════════════════════════════════════════════════════
async function fetchOrgSkills({ search, page, token }) {
  const params = new URLSearchParams();
  if (search) params.set("q", search);
  params.set("page",  String(page));
  params.set("limit", String(PAGE_SIZE));
  return apiRequest(`/api/v1/organizations/me/skills?${params.toString()}`, { token });
}

async function fetchCategories(token) {
  try {
    const data = await apiRequest("/api/v1/organizations/me/categories", { token });
    return data.categories ?? [];
  } catch {
    return [];
  }
}

async function saveOrgSkill({ skill, token }) {
  const body = {
    normalized_skill: skill.normalizedSkill,
    category:         skill.category    || null,
    description:      skill.description || "",
    // Parse comma-separated alias string → clean array; always send the field.
    aliases: (skill.aliasesText || "")
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean),
  };
  if (skill.id) {
    return apiRequest(`/api/v1/organizations/me/skills/${skill.id}`, {
      method: "PUT",
      token,
      body: JSON.stringify(body),
    });
  }
  return apiRequest("/api/v1/organizations/me/skills", {
    method: "POST",
    token,
    body: JSON.stringify(body),
  });
}

async function deleteOrgSkill({ id, token }) {
  return apiRequest(`/api/v1/organizations/me/skills/${id}`, { method: "DELETE", token });
}

async function requestCatalogueAddition({ id, token }) {
  return apiRequest(`/api/v1/organizations/me/skills/${id}/request-catalogue`, {
    method: "POST",
    token,
    body: JSON.stringify({}),
  });
}

async function promoteUnresolved({ unresolvedId, skill, token }) {
  return apiRequest(
    `/api/v1/organizations/me/unresolved/${unresolvedId}/promote`,
    {
      method: "POST",
      token,
      body: JSON.stringify({
        normalized_skill: skill.normalizedSkill,
        category:         skill.category     || null,
        description:      skill.description  || null,
      }),
    }
  );
}

const BLANK_ORG_SKILL = { rawSkill: "", normalizedSkill: "", category: "", description: "", aliasesText: "" };

// ── Shared skill form modal (Add Skill / Edit Skill) ──────────────────────────
function SkillFormModal({ initial, onSave, onClose, saving, saveError, token }) {
  const [form, setForm] = useState(() => {
    if (!initial) return BLANK_ORG_SKILL;
    // Map API response fields → form fields.
    // aliases comes from the list endpoint as string[]; join for the text input.
    return {
      rawSkill:        initial.rawSkill        ?? "",
      normalizedSkill: initial.normalizedSkill ?? "",
      category:        initial.category        ?? "",
      description:     initial.description     ?? initial.notes ?? "",
      aliasesText:     Array.isArray(initial.aliases)
                         ? initial.aliases.join(", ")
                         : "",
    };
  });
  const [categories, setCategories] = useState([]);
  const isEdit = Boolean(initial?.id);

  useEffect(() => {
    fetchCategories(token).then(setCategories);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function handleChange(e) { setForm((prev) => ({ ...prev, [e.target.name]: e.target.value })); }
  function handleSubmit(e) {
    e.preventDefault();
    onSave(isEdit ? { ...form, id: initial.id } : form);
  }
  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label={isEdit ? "Edit skill" : "Add skill"}>
      <div className="modal-card modal-card--wide">
        <div className="modal-header">
          <h2 className="modal-title">{isEdit ? "Edit Skill" : "Add Skill"}</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {saveError && <div className="modal-error" role="alert"><strong>Could not save.</strong> {saveError}</div>}
        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="normalizedSkill">Normalized Skill <span className="required">*</span></label>
            <input id="normalizedSkill" name="normalizedSkill" type="text" value={form.normalizedSkill} onChange={handleChange} placeholder="e.g. React" required />
            <span className="field-hint">The canonical standardised skill name.</span>
          </div>
          <div className="form-field">
            <label htmlFor="category">Category <span className="required">*</span></label>
            <select id="category" name="category" value={form.category} onChange={handleChange} required>
              <option value="">— select a category —</option>
              {categories.map((cat) => <option key={cat} value={cat}>{cat}</option>)}
            </select>
            <span className="field-hint">Choose from the canonical catalogue categories.</span>
          </div>
          <div className="form-field">
            <label htmlFor="description">Description <span className="required">*</span></label>
            <textarea
              id="description"
              name="description"
              rows={3}
              value={form.description}
              onChange={handleChange}
              placeholder="Describe what this skill entails…"
              required
            />
            <span className="field-hint">A brief description of the skill is required.</span>
          </div>
          <div className="form-field">
            <label htmlFor="aliasesText">Aliases</label>
            <input
              id="aliasesText"
              name="aliasesText"
              type="text"
              value={form.aliasesText}
              onChange={handleChange}
              placeholder="e.g. ReactJS, React.js, React Framework"
            />
            <span className="field-hint">Optional. Separate multiple aliases with a comma.</span>
          </div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={saving || !form.description.trim()}>
              {saving ? "Saving…" : isEdit ? "Save changes" : "Add skill"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Catalogue request status badge (org-facing) ───────────────────────────────
function CatalogueStatusBadge({ status }) {
  const cfg = {
    not_submitted: { label: "Not in Catalogue", cls: "badge-not-submitted" },
    pending:       { label: "Pending Review",    cls: "badge-pending" },
    approved:      { label: "Approved",          cls: "badge-approved" },
    rejected:      { label: "Rejected",          cls: "badge-rejected" },
  };
  const { label, cls } = cfg[status] ?? { label: status ?? "Unknown", cls: "badge-not-submitted" };
  return <span className={`catalogue-status-badge ${cls}`}>{label}</span>;
}

// ── Single org skill row ───────────────────────────────────────────────────────
function OrgSkillRow({ item, isAdmin, onEdit, onDelete, isEligible, checked, onToggle, onStatusChange }) {
  const [localStatus, setLocalStatus] = useState(item.reviewStatus ?? "not_submitted");

  useEffect(() => { setLocalStatus(item.reviewStatus ?? "not_submitted"); }, [item.reviewStatus]);

  return (
    <tr>
      {isAdmin && (
        <td className="cell-checkbox">
          {isEligible
            ? <input type="checkbox" checked={checked} onChange={onToggle} aria-label={`Select ${item.rawSkill}`} />
            : null}
        </td>
      )}
      <td className="cell-raw">{item.rawSkill}</td>
      <td className="cell-skill">{item.normalizedSkill || <span className="cell-empty">—</span>}</td>
      <td className="cell-category">{item.category ? <span className="category-tag">{item.category}</span> : <span className="cell-empty">—</span>}</td>
      <td className="cell-description">{item.description || <span className="cell-empty">—</span>}</td>
      <td className="cell-aliases">
        <AliasPopover aliases={item.aliases ?? []} skillName={item.normalizedSkill || item.rawSkill} />
      </td>
      <td className="cell-catalogue-status">
        <CatalogueStatusBadge status={localStatus} />
        {isAdmin && localStatus === "pending" && (
          <span className="cell-catalogue-awaiting">Awaiting review</span>
        )}
      </td>
      {isAdmin && (
        <td className="cell-actions">
          <button className="action-btn" onClick={onEdit} aria-label={`Edit ${item.rawSkill}`}>Edit</button>
          <button className="action-btn action-btn--delete" onClick={onDelete} aria-label={`Delete ${item.rawSkill}`}>Delete</button>
        </td>
      )}
    </tr>
  );
}

function OrgSkillsPage({ session }) {
  const isAdmin = session.role === "Admin";
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [debouncedSearch, setDebouncedSearch] = useState(search);
  const [modalOpen, setModalOpen] = useState(false);
  const [editTarget, setEditTarget] = useState(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [deleteError, setDeleteError] = useState(null);
  // ── Bulk catalogue selection ──────────────────────────────────────────────
  const [selectedIds, setSelectedIds] = useState(new Set());
  const [bulkSubmitting, setBulkSubmitting] = useState(false);
  const [bulkResult, setBulkResult] = useState(null);

  useEffect(() => { const t = setTimeout(() => setDebouncedSearch(search), 400); return () => clearTimeout(t); }, [search]);
  useEffect(() => { setPage(1); }, [debouncedSearch]);
  // Clear selection whenever page or search changes
  useEffect(() => { setSelectedIds(new Set()); setBulkResult(null); }, [debouncedSearch, page]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try { const data = await fetchOrgSkills({ search: debouncedSearch, page, token: session.token }); setItems(data.items ?? []); setTotal(data.total ?? 0); }
    catch (err) { setError(err.message || "An unexpected error occurred."); setItems([]); setTotal(0); }
    finally { setLoading(false); }
  }, [session.orgId, debouncedSearch, page]);

  useEffect(() => { load(); }, [load]);

  function openAdd() { setEditTarget(null); setSaveError(null); setDeleteError(null); setModalOpen(true); }
  function openEdit(item) { setEditTarget(item); setSaveError(null); setDeleteError(null); setModalOpen(true); }
  function closeModal() { setModalOpen(false); setEditTarget(null); setSaveError(null); }

  async function handleSave(formData) {
    setSaving(true); setSaveError(null);
    try { await saveOrgSkill({ skill: formData, token: session.token }); closeModal(); load(); }
    catch (err) { setSaveError(err.message || "An unexpected error occurred."); }
    finally { setSaving(false); }
  }

  async function handleDelete(item) {
    setDeleteError(null);
    if (!window.confirm(`Delete "${item.rawSkill || item.normalizedSkill}" from your organisation skills?`)) return;
    try { await deleteOrgSkill({ id: item.id, token: session.token }); load(); }
    catch (err) { setDeleteError(err.message || "Delete failed."); }
  }

  // ── Bulk catalogue request ────────────────────────────────────────────────
  const eligibleIds = items
    .filter((i) => { const s = i.reviewStatus ?? "not_submitted"; return s === "not_submitted" || s === "rejected"; })
    .map((i) => i.id);

  async function handleBulkRequest() {
    if (selectedIds.size === 0 || bulkSubmitting) return;
    setBulkSubmitting(true); setBulkResult(null);
    const toSubmit = items.filter((i) => selectedIds.has(i.id));
    const results = await Promise.allSettled(
      toSubmit.map((item) =>
        requestCatalogueAddition({ id: item.id, token: session.token })
          .then((res) => ({ id: item.id, status: res.reviewStatus ?? "pending" }))
      )
    );
    const succeeded = new Set();
    const failed = [];
    results.forEach((r, idx) => {
      if (r.status === "fulfilled") succeeded.add(toSubmit[idx].id);
      else failed.push({ id: toSubmit[idx].id, label: toSubmit[idx].rawSkill || toSubmit[idx].normalizedSkill, error: r.reason?.message || "Request failed." });
    });
    setItems((prev) => prev.map((i) => succeeded.has(i.id) ? { ...i, reviewStatus: "pending" } : i));
    setSelectedIds(new Set(failed.map((f) => f.id)));
    setBulkResult({ success: succeeded.size, failed });
    setBulkSubmitting(false);
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Organization Skills</h1>
          <p className="page-subtitle">Skills for <strong>{session.orgName}</strong> ({session.orgId}).&ensp;{!loading && !error && <span>{total.toLocaleString()} {total === 1 ? "skill" : "skills"}</span>}</p>
        </div>
        {isAdmin && <button id="add-org-skill-btn" className="btn-primary" onClick={openAdd}>+ Add Skill</button>}
      </div>
      <div className="toolbar"><SearchBar id="org-skills-search" value={search} onChange={setSearch} placeholder="Search organisation skills…" label="Search organisation skills" /></div>
      {deleteError && <div className="state-error" role="alert"><strong>Delete failed.</strong><p>{deleteError}</p></div>}
      {loading && <div className="state-loading" aria-live="polite"><span className="spinner" aria-hidden="true" />Loading skills…</div>}
      {!loading && error && <div className="state-error" role="alert"><strong>Could not load organisation skills.</strong><p>{error}</p><button className="retry-btn" onClick={load}>Try again</button></div>}
      {!loading && !error && (
        <>
          {/* Bulk action bar — only visible to admins when items are on-screen */}
          {isAdmin && items.length > 0 && (
            <>
              <div className="bulk-action-bar">
                <span className="bulk-action-count">
                  {selectedIds.size > 0 ? `${selectedIds.size} selected` : `${eligibleIds.length} eligible skill${eligibleIds.length !== 1 ? "s" : ""}`}
                </span>
                <button
                  className="btn-primary"
                  onClick={handleBulkRequest}
                  disabled={selectedIds.size === 0 || bulkSubmitting}
                >
                  {bulkSubmitting ? "Submitting…" : `Request Catalogue Addition (${selectedIds.size})`}
                </button>
              </div>
              {bulkResult && (
                <div className={bulkResult.failed.length === 0 ? "state-success" : "state-error"} role="status">
                  {bulkResult.success > 0 && <p>{bulkResult.success} skill{bulkResult.success !== 1 ? "s" : ""} submitted successfully.</p>}
                  {bulkResult.failed.map((f) => <p key={f.id}>"{f.label}": {f.error}</p>)}
                </div>
              )}
            </>
          )}
          {items.length === 0
            ? <div className="table-empty"><p>No skills found. {isAdmin ? 'Use the "Add Skill" button to get started.' : "Contact your admin to add skills."}</p></div>
            : (
              <div className="table-wrapper">
                <table className="data-table" aria-label="Organisation skills">
                  <thead>
                    <tr>
                      {isAdmin && (
                        <th scope="col" className="cell-checkbox">
                          <input
                            type="checkbox"
                            aria-label="Select all eligible skills"
                            checked={eligibleIds.length > 0 && eligibleIds.every((id) => selectedIds.has(id))}
                            ref={(el) => {
                              if (el) el.indeterminate = eligibleIds.some((id) => selectedIds.has(id)) && !eligibleIds.every((id) => selectedIds.has(id));
                            }}
                            onChange={(e) => setSelectedIds(e.target.checked ? new Set(eligibleIds) : new Set())}
                            disabled={eligibleIds.length === 0}
                          />
                        </th>
                      )}
                      <th scope="col">Raw Skill</th>
                      <th scope="col">Normalized Skill</th>
                      <th scope="col">Category</th>
                      <th scope="col">Description</th>
                      <th scope="col">Aliases</th>
                      <th scope="col">Catalogue Status</th>
                      {isAdmin && <th scope="col"><span className="sr-only">Actions</span></th>}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => {
                      const eligible = eligibleIds.includes(item.id);
                      return (
                        <OrgSkillRow
                          key={item.id}
                          item={item}
                          isAdmin={isAdmin}
                          onEdit={() => openEdit(item)}
                          onDelete={() => handleDelete(item)}
                          isEligible={eligible}
                          checked={selectedIds.has(item.id)}
                          onToggle={() => setSelectedIds((prev) => {
                            const next = new Set(prev);
                            next.has(item.id) ? next.delete(item.id) : next.add(item.id);
                            return next;
                          })}
                          onStatusChange={(id, status) => setItems((prev) => prev.map((i) => i.id === id ? { ...i, reviewStatus: status } : i))}
                        />
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )
          }
          <Paginator page={page} total={total} pageSize={PAGE_SIZE} onPrev={() => setPage((p) => p - 1)} onNext={() => setPage((p) => p + 1)} />
        </>
      )}
      {modalOpen && <SkillFormModal initial={editTarget} onSave={handleSave} onClose={closeModal} saving={saving} saveError={saveError} token={session.token} />}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// UNRESOLVED SKILLS PAGE
// ══════════════════════════════════════════════════════════════════════════════
async function fetchUnresolvedSkills({ search, page, token }) {
  const params = new URLSearchParams();
  if (search) params.set("q", search);
  params.set("page",  String(page));
  params.set("limit", String(PAGE_SIZE));
  // Organization is resolved server-side from the Bearer token.
  return apiRequest(`/api/v1/organizations/me/unresolved?${params.toString()}`, { token });
}

async function resolveSkill({ resolution, token }) {
  return apiRequest(
    `/api/v1/organizations/me/unresolved/${resolution.id}/resolve`,
    {
      method: "POST",
      token,
      body: JSON.stringify({
        normalized_skill: resolution.normalizedSkill || null,
        category: resolution.category || null,
        notes: resolution.notes || null,
      }),
    }
  );
}

async function updateUnresolvedSkill({ id, input, token }) {
  return apiRequest(
    `/api/v1/organizations/me/unresolved/${id}`,
    {
      method: "PUT",
      token,
      body: JSON.stringify({ input }),
    }
  );
}

async function deleteUnresolvedSkill({ id, token }) {
  return apiRequest(
    `/api/v1/organizations/me/unresolved/${id}`,
    { method: "DELETE", token }
  );
}

async function approveUnresolvedSkill({ id, payload, token }) {
  return apiRequest(
    `/api/v1/organizations/me/unresolved/${id}/approve`,
    { method: "POST", token, body: JSON.stringify(payload) }
  );
}

function ConfidencePill({ value }) {
  const pct = Math.round((value ?? 0) * 100);
  let level = "low";
  if (pct >= 85) level = "high";
  else if (pct >= 60) level = "mid";
  return <span className={`confidence-pill confidence-pill--${level}`}>{pct}%</span>;
}

function ResolveModal({ item, onResolve, onClose, saving, saveError }) {
  const [form, setForm] = useState({ normalizedSkill: item.suggestion?.normalizedSkill ?? "", category: item.suggestion?.category ?? "", notes: "" });
  function handleChange(e) { setForm((prev) => ({ ...prev, [e.target.name]: e.target.value })); }
  function handleSubmit(e) { e.preventDefault(); onResolve({ id: item.id, ...form }); }
  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }
  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Resolve skill">
      <div className="modal-card modal-card--wide">
        <div className="modal-header"><h2 className="modal-title">Resolve Skill</h2><button className="modal-close" onClick={onClose} aria-label="Close">✕</button></div>
        <div className="resolve-context">
          <div className="resolve-context-row"><span className="resolve-label">Raw input</span><span className="resolve-value resolve-value--raw">{item.rawSkill}</span></div>
          {item.suggestion && <div className="resolve-context-row"><span className="resolve-label">Pipeline suggestion</span><span className="resolve-value">{item.suggestion.normalizedSkill}<ConfidencePill value={item.suggestion.confidence} /></span></div>}
          {item.suggestion?.description && <div className="resolve-context-row"><span className="resolve-label">Description</span><span className="resolve-value resolve-value--muted">{item.suggestion.description}</span></div>}
        </div>
        {saveError && <div className="modal-error" role="alert"><strong>Could not resolve.</strong> {saveError}</div>}
        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="form-field"><label htmlFor="resolve-normalizedSkill">Accept or correct the normalized skill <span className="required">*</span></label><input id="resolve-normalizedSkill" name="normalizedSkill" type="text" value={form.normalizedSkill} onChange={handleChange} placeholder="Normalized skill name" required /><span className="field-hint">Edit this field to override the pipeline suggestion.</span></div>
          <div className="form-field"><label htmlFor="resolve-category">Category</label><input id="resolve-category" name="category" type="text" value={form.category} onChange={handleChange} placeholder="e.g. Data Engineering" /></div>
          <div className="form-field"><label htmlFor="resolve-notes">Resolution notes</label><textarea id="resolve-notes" name="notes" rows={2} value={form.notes} onChange={handleChange} placeholder="Optional: why you accepted or overrode the suggestion…" /></div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="btn-resolve" disabled={saving}>{saving ? "Resolving…" : "Confirm resolution"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}

function EditUnresolvedModal({ item, onSave, onClose, saving, saveError }) {
  const [inputText, setInputText] = useState(item.rawSkill ?? "");
  function handleSubmit(e) {
    e.preventDefault();
    const trimmed = inputText.trim();
    if (!trimmed) return;
    onSave({ id: item.id, input: trimmed });
  }
  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }
  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Edit unresolved skill">
      <div className="modal-card">
        <div className="modal-header">
          <h2 className="modal-title">Edit Unresolved Skill</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {saveError && <div className="modal-error" role="alert"><strong>Could not update.</strong> {saveError}</div>}
        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="edit-unresolved-input">Raw Input <span className="required">*</span></label>
            <input
              id="edit-unresolved-input"
              type="text"
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              placeholder="Correct the skill name…"
              required
              autoFocus // eslint-disable-line jsx-a11y/no-autofocus
            />
            <span className="field-hint">Correct the raw input text for this unresolved skill.</span>
          </div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={saving || !inputText.trim()}>
              {saving ? "Saving…" : "Save changes"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Promote-to-org-skill modal ────────────────────────────────────────────────
function AddToOrgSkillsModal({ item, onSave, onClose, saving, saveError, token }) {
  const [form, setForm] = useState({
    rawSkill:        item.rawSkill ?? "",
    normalizedSkill: "",
    category:        "",
    description:     "",
  });
  const [categories, setCategories] = useState([]);

  useEffect(() => {
    fetchCategories(token).then(setCategories);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  function handleChange(e) { setForm((prev) => ({ ...prev, [e.target.name]: e.target.value })); }
  function handleSubmit(e) {
    e.preventDefault();
    onSave({ unresolvedId: item.id, skill: form });
  }
  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Add to Organisation Skills">
      <div className="modal-card modal-card--wide">
        <div className="modal-header">
          <h2 className="modal-title">Add to Organisation Skills</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="resolve-context">
          <div className="resolve-context-row">
            <span className="resolve-label">Unresolved input</span>
            <span className="resolve-value resolve-value--raw">{item.rawSkill}</span>
          </div>
        </div>
        {saveError && <div className="modal-error" role="alert"><strong>Could not add skill.</strong> {saveError}</div>}
        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="promote-normalizedSkill">Normalized Skill <span className="required">*</span></label>
            <input id="promote-normalizedSkill" name="normalizedSkill" type="text" value={form.normalizedSkill} onChange={handleChange} placeholder="e.g. React" required />
            <span className="field-hint">The canonical standardised name for this skill.</span>
          </div>
          <div className="form-field">
            <label htmlFor="promote-category">Category <span className="required">*</span></label>
            <select id="promote-category" name="category" value={form.category} onChange={handleChange} required>
              <option value="">— select a category —</option>
              {categories.map((cat) => <option key={cat} value={cat}>{cat}</option>)}
            </select>
            <span className="field-hint">Choose from the canonical catalogue categories.</span>
          </div>
          <div className="form-field">
            <label htmlFor="promote-description">Description</label>
            <textarea id="promote-description" name="description" rows={2} value={form.description} onChange={handleChange} placeholder="Optional description…" />
          </div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={saving}>{saving ? "Adding…" : "Add to Organisation Skills"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Duplicate-approve modal ───────────────────────────────────────────────────
/**
 * DuplicateApproveModal — shown when suggestion.duplicate_check.has_duplicates
 * is true.
 *
 * - duplicate_found: single (or primary) match auto-selected; "Use Existing Skill"
 * - conflict:        admin picks from multiple matches; "Use Selected Skill"
 *
 * onReject lets the admin reject directly from this modal.
 */
function DuplicateApproveModal({ item, onApprove, onReject, onClose, saving, saveError }) {
  const dc = item.suggestion?.duplicate_check || {};
  const dupStatus = dc.status || "duplicate_found";
  const matches = Array.isArray(dc.matches) ? dc.matches : [];

  // Deduplicate by canonical_skill_id
  const uniqueSkills = [];
  const seenIds = new Set();
  for (const m of matches) {
    const id = m.canonical_skill_id;
    if (id != null && !seenIds.has(id)) {
      seenIds.add(id);
      uniqueSkills.push(m);
    }
  }

  const isConflict = dupStatus === "conflict";

  // For duplicate_found, auto-select the first match so the button is immediately active.
  // For conflict, start unselected so admin must consciously choose.
  const [selectedId, setSelectedId] = useState(
    !isConflict && uniqueSkills.length > 0 ? uniqueSkills[0].canonical_skill_id : null
  );

  const bannerCls = isConflict
    ? "dup-status-banner dup-status-banner--conflict"
    : "dup-status-banner dup-status-banner--duplicate";
  const bannerMsg = isConflict
    ? "Conflict: the generated suggestion matches multiple existing canonical skills. Select the correct one below."
    : "Duplicate detected: the generated suggestion matches an existing canonical skill.";

  const primaryLabel = isConflict ? "Use Selected Skill" : "Use Existing Skill";

  function handleSubmit(e) {
    e.preventDefault();
    if (selectedId == null) return;
    onApprove({ id: item.id, payload: { canonical_skill_id: selectedId } });
  }

  function handleRejectClick() {
    if (onReject) onReject(item);
    onClose();
  }

  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }

  function matchTypeLabel(m) {
    const parts = [];
    if (m.match_type === "canonical_name") parts.push("matches canonical name");
    else if (m.match_type === "alias")     parts.push("matches alias");
    if (m.matched_value && m.matched_value !== m.canonical_name) {
      parts.push('via "' + m.matched_value + '"');
    }
    if (m.generated_value) {
      const genType = m.generated_type === "alias" ? "generated alias" : "generated name";
      parts.push('(' + genType + ': "' + m.generated_value + '")');
    }
    return parts.join(" · ");
  }

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Review duplicate suggestion">
      <div className="modal-card modal-card--wide">
        <div className="modal-header">
          <h2 className="modal-title">
            {isConflict ? "Resolve Conflict" : "Duplicate Match Found"}
          </h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="resolve-context">
          <div className="resolve-context-row">
            <span className="resolve-label">Original input</span>
            <span className="resolve-value resolve-value--raw">{item.rawSkill}</span>
          </div>
          {(item.suggestion?.name || item.suggestion?.normalizedSkill) && (
            <div className="resolve-context-row">
              <span className="resolve-label">Generated suggestion</span>
              <span className="resolve-value">{item.suggestion.name || item.suggestion.normalizedSkill}</span>
            </div>
          )}
        </div>
        <div className={bannerCls}>{bannerMsg}</div>
        {saveError && (
          <div className="modal-error" role="alert">
            <strong>Could not save.</strong> {saveError}
          </div>
        )}
        <form onSubmit={handleSubmit}>
          {/* duplicate_found: show the matched skill prominently, no radio needed */}
          {!isConflict && uniqueSkills.length > 0 && (
            <div className="dup-match-list">
              <div className="dup-match-option dup-match-option--selected" style={{ cursor: "default" }}>
                <div>
                  <div className="dup-match-name">{uniqueSkills[0].canonical_name}</div>
                  <div className="dup-match-meta">{matchTypeLabel(uniqueSkills[0])}</div>
                </div>
              </div>
            </div>
          )}

          {/* conflict: radio selection among all distinct matches */}
          {isConflict && (
            <>
              <p style={{ fontSize: "0.875rem", color: "var(--color-muted)", margin: "0 0 10px" }}>
                Select the canonical skill this input should be mapped to:
              </p>
              <div className="dup-match-list">
                {uniqueSkills.map((m) => (
                  <label
                    key={m.canonical_skill_id}
                    className={"dup-match-option" + (selectedId === m.canonical_skill_id ? " dup-match-option--selected" : "")}
                  >
                    <input
                      type="radio"
                      name="dup-canonical"
                      value={m.canonical_skill_id}
                      checked={selectedId === m.canonical_skill_id}
                      onChange={() => setSelectedId(m.canonical_skill_id)}
                    />
                    <div>
                      <div className="dup-match-name">{m.canonical_name}</div>
                      <div className="dup-match-meta">{matchTypeLabel(m)}</div>
                    </div>
                  </label>
                ))}
                {uniqueSkills.length === 0 && (
                  <p className="cell-empty">No matching canonical skills available.</p>
                )}
              </div>
            </>
          )}

          <div className="modal-actions">
            <button
              type="button"
              className="action-btn action-btn--delete"
              onClick={handleRejectClick}
              disabled={saving}
              style={{ marginRight: "auto" }}
            >
              Reject
            </button>
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button
              type="submit"
              className="btn-primary btn-resolve"
              disabled={saving || selectedId == null}
            >
              {saving ? "Saving…" : primaryLabel}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Edit-and-approve modal ────────────────────────────────────────────────────
/**
 * EditAndApproveModal — lets the admin review and edit a Groq-generated
 * suggestion before approving it and promoting it to an organisation skill.
 */
function EditAndApproveModal({ item, onApprove, onClose, saving, saveError }) {
  const s = item.suggestion || {};
  const hasDuplicates = Boolean(s.duplicate_check?.has_duplicates);
  const initialName    = s.name        || s.normalizedSkill || "";
  const initialDesc    = s.description || "";
  const initialCat     = s.category    || "";
  const initialAliases = Array.isArray(s.aliases) ? s.aliases.join(", ") : "";

  const [form, setForm] = useState({
    name:        initialName,
    description: initialDesc,
    category:    initialCat,
    aliasesText: initialAliases,
  });
  const [validationError, setValidationError] = useState(null);

  function handleChange(e) {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
  }

  function handleSubmit(e) {
    e.preventDefault();
    if (hasDuplicates) return; // blocked — use Approve button instead
    const name = form.name.trim();
    if (!name) { setValidationError("Skill name is required."); return; }
    setValidationError(null);
    const aliases = form.aliasesText
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean);
    onApprove({
      id: item.id,
      payload: {
        name,
        description: form.description.trim() || null,
        category:    form.category.trim()    || null,
        aliases,
      },
    });
  }

  function handleBackdropClick(e) {
    if (e.target === e.currentTarget) onClose();
  }

  const displayError = validationError || saveError;

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Edit and approve skill suggestion">
      <div className="modal-card modal-card--wide">
        <div className="modal-header">
          <h2 className="modal-title">Edit &amp; Approve Suggestion</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="resolve-context">
          <div className="resolve-context-row">
            <span className="resolve-label">Original input</span>
            <span className="resolve-value resolve-value--raw">{item.rawSkill}</span>
          </div>
        </div>
        {/* Duplicate warning — editing is not allowed when duplicates are detected */}
        {hasDuplicates && (
          <div className="dup-status-banner dup-status-banner--duplicate" role="alert">
            This suggestion matches an existing canonical skill. Close this modal and use the <strong>Approve</strong> button to select the correct match.
          </div>
        )}
        {displayError && (
          <div className="modal-error" role="alert">
            <strong>Could not approve.</strong> {displayError}
          </div>
        )}
        <form className="modal-form" onSubmit={handleSubmit}>
          <div className="form-field">
            <label htmlFor="eam-name">Skill Name <span className="required">*</span></label>
            <input
              id="eam-name"
              name="name"
              type="text"
              value={form.name}
              onChange={handleChange}
              placeholder="Canonical skill name"
              required
              disabled={hasDuplicates}
              autoFocus // eslint-disable-line jsx-a11y/no-autofocus
            />
            <span className="field-hint">The standardised canonical name for this skill.</span>
          </div>
          <div className="form-field">
            <label htmlFor="eam-description">Description</label>
            <textarea
              id="eam-description"
              name="description"
              rows={2}
              value={form.description}
              onChange={handleChange}
              placeholder="Brief description of the skill…"
              disabled={hasDuplicates}
            />
          </div>
          <div className="form-field">
            <label htmlFor="eam-category">Category</label>
            <input
              id="eam-category"
              name="category"
              type="text"
              value={form.category}
              onChange={handleChange}
              placeholder="e.g. Data Engineering"
              disabled={hasDuplicates}
            />
          </div>
          <div className="form-field">
            <label htmlFor="eam-aliases">Aliases</label>
            <input
              id="eam-aliases"
              name="aliasesText"
              type="text"
              value={form.aliasesText}
              onChange={handleChange}
              placeholder="Comma-separated aliases, e.g. Py, Python 3, CPython"
              disabled={hasDuplicates}
            />
            <span className="field-hint">Separate multiple aliases with a comma.</span>
          </div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="btn-primary btn-resolve" disabled={saving || !form.name.trim() || hasDuplicates}>
              {saving ? "Approving…" : "Save & Approve"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Access denied panel ───────────────────────────────────────────────────────
function AccessDeniedPage() {
  return (
    <div className="placeholder-page">
      <div className="placeholder-inner">
        <div className="placeholder-icon" aria-hidden="true">🔒</div>
        <h2>Access Denied</h2>
        <p>This section is restricted to Admin accounts. Contact your administrator if you believe this is an error.</p>
      </div>
    </div>
  );
}

// ── Role guard — delegates so hooks are always called unconditionally ──────────
function UnresolvedPage({ session }) {
  if (session.role !== "Admin") return <AccessDeniedPage />;
  return <UnresolvedAdminPage session={session} />;
}

// ── Admin-only implementation (hooks always run here) ─────────────────────────
function UnresolvedAdminPage({ session }) {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [debouncedSearch, setDebouncedSearch] = useState(search);

  // Inline approve (one-click)
  const [approveTarget, setApproveTarget]   = useState(null);
  const [approving, setApproving]           = useState(false);
  const [approveError, setApproveError]     = useState(null);

  // Edit-then-approve modal
  const [editApproveTarget, setEditApproveTarget] = useState(null);
  const [editApproving, setEditApproving]         = useState(false);
  const [editApproveError, setEditApproveError]   = useState(null);

  // Duplicate-approve modal (when suggestion has has_duplicates: true)
  const [dupApproveTarget, setDupApproveTarget] = useState(null);
  const [dupApproving, setDupApproving]         = useState(false);
  const [dupApproveError, setDupApproveError]   = useState(null);

  // Success banner
  const [successMsg, setSuccessMsg] = useState(null);

  useEffect(() => { const t = setTimeout(() => setDebouncedSearch(search), 400); return () => clearTimeout(t); }, [search]);
  useEffect(() => { setPage(1); }, [debouncedSearch]);

  // Auto-dismiss success banner after 3.5 s
  useEffect(() => {
    if (!successMsg) return;
    const t = setTimeout(() => setSuccessMsg(null), 3500);
    return () => clearTimeout(t);
  }, [successMsg]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data = await fetchUnresolvedSkills({ search: debouncedSearch, page, token: session.token });
      setItems(data.items ?? []);
      setTotal(data.total ?? 0);
    } catch (err) {
      setError(err.message || "An unexpected error occurred.");
      setItems([]); setTotal(0);
    } finally { setLoading(false); }
  }, [session.orgId, debouncedSearch, page]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  // ── One-click approve ────────────────────────────────────────────────────────
  async function handleApprove(item) {
    // If the suggestion has duplicate matches, open the selection modal instead.
    if (item.suggestion?.duplicate_check?.has_duplicates) {
      setDupApproveError(null);
      setDupApproveTarget(item);
      return;
    }
    setApproveTarget(item); setApproving(true); setApproveError(null);
    const s = item.suggestion || {};
    const payload = {
      name:        s.name        || s.normalizedSkill || "",
      description: s.description ?? null,
      category:    s.category    ?? null,
      aliases:     Array.isArray(s.aliases) ? s.aliases : [],
    };
    try {
      await approveUnresolvedSkill({ id: item.id, payload, token: session.token });
      setSuccessMsg(`"${payload.name}" approved and added to organisation skills.`);
      load();
    } catch (err) {
      setApproveError(err.message || "Approval failed.");
    } finally {
      setApproving(false);
      setApproveTarget(null);
    }
  }

  // ── Duplicate-approve ────────────────────────────────────────────────────────
  async function handleDupApprove({ id, payload }) {
    setDupApproving(true); setDupApproveError(null);
    try {
      const result = await approveUnresolvedSkill({ id, payload, token: session.token });
      setDupApproveTarget(null);
      const canonicalName = result?.canonical_name;
      setSuccessMsg(
        canonicalName
          ? `\"${result.raw_skill}" mapped to canonical skill "${canonicalName}".`  
          : "Input mapped to existing canonical skill."
      );
      load();
    } catch (err) {
      setDupApproveError(err.message || "Approval failed.");
    } finally {
      setDupApproving(false);
    }
  }

  // ── Edit-then-approve ────────────────────────────────────────────────────────
  async function handleEditApprove({ id, payload }) {
    setEditApproving(true); setEditApproveError(null);
    try {
      await approveUnresolvedSkill({ id, payload, token: session.token });
      setEditApproveTarget(null);
      setSuccessMsg(`"${payload.name}" approved and added to organisation skills.`);
      load();
    } catch (err) {
      setEditApproveError(err.message || "Approval failed.");
    } finally {
      setEditApproving(false);
    }
  }

  // ── Reject (delete) ──────────────────────────────────────────────────────────
  async function handleReject(item) {
    if (!window.confirm(`Reject and delete "${item.rawSkill}"? This cannot be undone.`)) return;
    try {
      await deleteUnresolvedSkill({ id: item.id, token: session.token });
      load();
    } catch (err) {
      alert(`Reject failed: ${err.message}`);
    }
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Unresolved Skills</h1>
          <p className="page-subtitle">
            Skills from <strong>{session.orgName}</strong> that the pipeline could not confidently match.&ensp;
            {!loading && !error && <span>{total.toLocaleString()} pending</span>}
          </p>
        </div>
      </div>

      <div className="toolbar">
        <SearchBar id="unresolved-search" value={search} onChange={setSearch} placeholder="Search unresolved skills…" label="Search unresolved skills" />
      </div>

      {/* Success banner */}
      {successMsg && (
        <div className="state-success" role="status" aria-live="polite">
          ✓ {successMsg}
        </div>
      )}

      {/* Inline approve error */}
      {approveError && (
        <div className="state-error" role="alert">
          <strong>Approval failed.</strong> {approveError}
          <button className="retry-btn" onClick={() => setApproveError(null)}>Dismiss</button>
        </div>
      )}

      {loading && <div className="state-loading" aria-live="polite"><span className="spinner" aria-hidden="true" />Loading unresolved skills…</div>}
      {!loading && error && (
        <div className="state-error" role="alert">
          <strong>Could not load unresolved skills.</strong><p>{error}</p>
          <button className="retry-btn" onClick={load}>Try again</button>
        </div>
      )}

      {!loading && !error && (
        <>
          {items.length === 0
            ? <div className="table-empty table-empty--success"><p>🎉 No unresolved skills — everything has been reviewed.</p></div>
            : (
              <div className="table-wrapper">
                <table className="data-table" aria-label="Unresolved skills">
                  <thead>
                    <tr>
                      <th scope="col">Original Input</th>
                      <th scope="col">Suggested Skill</th>
                      <th scope="col">Description</th>
                      <th scope="col">Category</th>
                      <th scope="col">Aliases</th>
                      <th scope="col" className="th-actions">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => {
                      const s = item.suggestion || {};
                      const suggestedName = s.name || s.normalizedSkill;
                      const hasSuggestion = Boolean(suggestedName);
                      const hasDuplicates = Boolean(s.duplicate_check?.has_duplicates);
                      const isApprovingThis = approving && approveTarget?.id === item.id;
                      const suggestionAliases = Array.isArray(s.aliases) ? s.aliases : [];

                      return (
                        <tr key={item.id}>
                          <td className="cell-raw">{item.rawSkill}</td>
                          <td className="cell-skill">
                            {suggestedName ?? <span className="cell-empty">No suggestion</span>}
                            {hasDuplicates && (
                              <span className="dup-warning-badge" title="Duplicate detected — select matching canonical skill on approval">⚠ Duplicate</span>
                            )}
                          </td>
                          <td className="cell-description">
                            {s.description
                              ? <span className="cell-desc-text">{s.description}</span>
                              : <span className="cell-empty">—</span>}
                          </td>
                          <td>
                            {s.category
                              ? <span className="category-tag">{s.category}</span>
                              : <span className="cell-empty">—</span>}
                          </td>
                          <td className="cell-aliases">
                            <AliasPopover aliases={suggestionAliases} skillName={suggestedName || item.rawSkill} />
                          </td>
                          <td className="cell-actions">
                            {hasDuplicates ? (
                              /* Duplicate/conflict: only Review Duplicate + Reject */
                              <>
                                <button
                                  className="action-btn action-btn--edit"
                                  onClick={() => handleApprove(item)}
                                  aria-label={"Review duplicate for " + item.rawSkill}
                                >
                                  Review Duplicate
                                </button>
                                <button
                                  className="action-btn action-btn--delete"
                                  onClick={() => handleReject(item)}
                                  aria-label={"Reject " + item.rawSkill}
                                >
                                  Reject
                                </button>
                              </>
                            ) : (
                              /* No duplicate: normal Approve / Edit / Reject */
                              <>
                                {hasSuggestion && (
                                  <button
                                    className="action-btn action-btn--resolve"
                                    onClick={() => handleApprove(item)}
                                    disabled={isApprovingThis}
                                    aria-label={"Approve suggestion for " + item.rawSkill}
                                  >
                                    {isApprovingThis ? "Approving…" : "Approve"}
                                  </button>
                                )}
                                {hasSuggestion && (
                                  <button
                                    className="action-btn action-btn--edit"
                                    onClick={() => { setEditApproveTarget(item); setEditApproveError(null); }}
                                    aria-label={"Edit suggestion for " + item.rawSkill}
                                  >
                                    Edit
                                  </button>
                                )}
                                <button
                                  className="action-btn action-btn--delete"
                                  onClick={() => handleReject(item)}
                                  aria-label={"Reject " + item.rawSkill}
                                >
                                  Reject
                                </button>
                              </>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )
          }
          <Paginator page={page} total={total} pageSize={PAGE_SIZE} onPrev={() => setPage((p) => p - 1)} onNext={() => setPage((p) => p + 1)} />
        </>
      )}

      {editApproveTarget && (
        <EditAndApproveModal
          item={editApproveTarget}
          onApprove={handleEditApprove}
          onClose={() => { setEditApproveTarget(null); setEditApproveError(null); }}
          saving={editApproving}
          saveError={editApproveError}
        />
      )}
      {dupApproveTarget && (
        <DuplicateApproveModal
          item={dupApproveTarget}
          onApprove={handleDupApprove}
          onReject={handleReject}
          onClose={() => { setDupApproveTarget(null); setDupApproveError(null); }}
          saving={dupApproving}
          saveError={dupApproveError}
        />
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// NORMALIZATION OUTPUT PAGE
// ══════════════════════════════════════════════════════════════════════════════

async function fetchOutputResults({ search, status, page, token }) {
  const params = new URLSearchParams();
  if (search) params.set("q", search);
  if (status) params.set("status", status);
  params.set("page",  String(page));
  params.set("limit", String(PAGE_SIZE));
  return apiRequest(`/api/v1/organizations/me/history?${params.toString()}`, { token });
}

// ── Status badge ──────────────────────────────────────────────────────────────
const STATUS_META = {
  resolved:   { label: "Resolved",   cls: "status--resolved"   },
  unresolved: { label: "Unresolved", cls: "status--unresolved" },
  pending:    { label: "Pending",    cls: "status--pending"    },
  matched:    { label: "Matched",    cls: "status--resolved"   },
};

function StatusBadge({ value }) {
  const meta = STATUS_META[value?.toLowerCase()] ?? { label: value ?? "—", cls: "status--unknown" };
  return <span className={`status-badge ${meta.cls}`}>{meta.label}</span>;
}

// ── CSV export (client-side, no extra library) ────────────────────────────────
function exportCsv(items) {
  const headers = ["Input Skill", "Normalized Skill", "Version", "Category", "Description", "Status"];
  const rows = items.map((item) => [
    item.inputSkill      ?? "",
    item.normalizedSkill ?? "",
    item.version         ?? "",
    item.category        ?? "",
    item.description     ?? "",
    item.status          ?? "",
  ]);

  const escape = (val) => `"${String(val).replace(/"/g, '""')}"`;
  const csv = [headers, ...rows].map((r) => r.map(escape).join(",")).join("\r\n");

  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url  = URL.createObjectURL(blob);
  const a    = document.createElement("a");
  a.href     = url;
  a.download = `normalization-output-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// ── Main OutputPage component ─────────────────────────────────────────────────
function OutputPage({ session, outputCache, setOutputCache }) {
  const [search, setSearch]   = useState("");
  const [status, setStatus]   = useState("");
  const [page, setPage]       = useState(1);
  // Initialise from lifted cache so navigating back restores last results.
  const [items, setItems]     = useState(outputCache.items);
  const [total, setTotal]     = useState(outputCache.total);
  const [loading, setLoading] = useState(false);
  const [error, setError]     = useState(null);
  const [debouncedSearch, setDebouncedSearch] = useState(search);

  useEffect(() => { const t = setTimeout(() => setDebouncedSearch(search), 400); return () => clearTimeout(t); }, [search]);
  useEffect(() => { setPage(1); }, [debouncedSearch, status]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data = await fetchOutputResults({ search: debouncedSearch, status, page, token: session.token });
      const newItems = data.items ?? [];
      const newTotal = data.total ?? 0;
      setItems(newItems);
      setTotal(newTotal);
      setOutputCache({ items: newItems, total: newTotal });
    } catch (err) {
      setError(err.message || "An unexpected error occurred.");
      setItems([]); setTotal(0);
    } finally { setLoading(false); }
  }, [session.orgId, debouncedSearch, status, page]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  return (
    <div className="page">
      {/* Page header */}
      <div className="page-header">
        <div>
          <h1 className="page-title">Normalization Output</h1>
          <p className="page-subtitle">
            Results for <strong>{session.orgName}</strong>.&ensp;
            {!loading && !error && <span>{total.toLocaleString()} {total === 1 ? "result" : "results"}</span>}
          </p>
        </div>
        {/* Export button — only shown when there is data to export */}
        {items.length > 0 && (
          <button
            id="export-csv-btn"
            className="btn-secondary btn-export"
            onClick={() => exportCsv(items)}
            title="Download current page as CSV"
          >
            ↓ Export CSV
          </button>
        )}
      </div>

      {/* Toolbar: search + status filter */}
      <div className="toolbar">
        <SearchBar id="output-search" value={search} onChange={setSearch} placeholder="Search results…" label="Search normalization output" />
        <div className="toolbar-filter">
          <label htmlFor="output-status" className="sr-only">Filter by status</label>
          <select id="output-status" className="toolbar-select" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            <option value="matched">Matched</option>
            <option value="unresolved">Unresolved</option>
          </select>
        </div>
      </div>

      {/* States */}
      {loading && <div className="state-loading" aria-live="polite"><span className="spinner" aria-hidden="true" />Loading results…</div>}
      {!loading && error && (
        <div className="state-error" role="alert">
          <strong>Could not load normalization output.</strong>
          <p>{error}</p>
          <button className="retry-btn" onClick={load}>Try again</button>
        </div>
      )}
      {!loading && !error && (
        <>
          {items.length === 0
            ? <div className="table-empty"><p>No results matched your search. Try different keywords or clear the status filter.</p></div>
            : (
              <div className="table-wrapper">
                <table className="data-table" aria-label="Normalization output">
                  <thead>
                    <tr>
                      <th scope="col">Input Skill</th>
                      <th scope="col">Normalized Skill</th>
                      <th scope="col">Version</th>
                      <th scope="col">Category</th>
                      <th scope="col">Description</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((item) => (
                      <tr key={item.id}>
                        <td className="cell-raw">{item.inputSkill ?? <span className="cell-empty">—</span>}</td>
                        <td className="cell-skill">
                          {item.normalizedSkill ?? <span className="cell-empty">—</span>}
                          {item.status === "matched" && item.normalizedSkill && (
                            <div className="cell-skill-alias">
                              <AliasPopover aliases={item.aliases ?? []} skillName={item.normalizedSkill} />
                            </div>
                          )}
                        </td>
                        <td className="cell-version">{item.version ?? <span className="cell-empty">—</span>}</td>
                        <td>{item.category ? <span className="category-tag">{item.category}</span> : <span className="cell-empty">—</span>}</td>
                        <td className="cell-description">{item.description || <span className="cell-empty">—</span>}</td>
                        <td><StatusBadge value={item.status} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          }
          <Paginator page={page} total={total} pageSize={PAGE_SIZE} onPrev={() => setPage((p) => p - 1)} onNext={() => setPage((p) => p + 1)} />
        </>
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// NORMALIZE SKILL PAGE
// ══════════════════════════════════════════════════════════════════════════════

// ─────────────────────────────────────────────────────────────────────────────
// API STUB — connect this to your real backend normalization endpoint.
//
// Replace the thrown error with the real fetch call when the endpoint is ready.
//
// Expected request:
//   POST /api/normalize
//   Content-Type: application/json
//   { "skill": "react.js" }
//
// Expected response shape (all fields except normalized_skill are optional):
//   {
//     input_skill,       // string — the skill as submitted
//     normalized_skill,  // string — canonical normalized name
//     version,           // string — e.g. "v2.1"        (optional)
//     category,          // string — skill category      (optional)
//     description,       // string — description text    (optional)
//     status,            // "matched" | "unresolved" | "pending"  (optional)
//   }
//
// Adjust field names above to match your actual API response.
// ─────────────────────────────────────────────────────────────────────────────
// ── API helpers ───────────────────────────────────────────────────────────────
async function normalizeSkill({ skill, token }) {
  // POST /api/v1/normalize – returns NormalizationResponse[]
  const data = await apiRequest("/api/v1/normalize", {
    method: "POST",
    token,
    body: JSON.stringify({ input: skill }),
  });
  if (!Array.isArray(data)) {
    throw new Error("The normalization API returned an unexpected response. Expected a list of results.");
  }
  return data;
}

async function normalizeBatch({ inputs, token }) {
  // POST /api/v1/normalize/batch – returns { results: MultiNormalizationItem[] }
  const data = await apiRequest("/api/v1/normalize/batch", {
    method: "POST",
    token,
    body: JSON.stringify({ inputs }),
  });
  if (!data || !Array.isArray(data.results)) {
    throw new Error("The batch normalization API returned an unexpected response.");
  }
  return data.results; // list of { source_index, result: NormalizationResponse }
}

const UNIFIED_MAX = 500;

function NormalizeSkillPage({ token }) {
  // ── Input state ──────────────────────────────────────────────────────────
  const [inputText, setInputText]             = useState("");
  const [loading, setLoading]                 = useState(false);
  const [error, setError]                     = useState(null);
  const [results, setResults]                 = useState(null);
  const [progress, setProgress]               = useState(null);
  const [validationError, setValidationError] = useState(null);

  // ── Parse skills: split on newlines AND commas ───────────────────────────
  function parseSkills(text) {
    return text.split(/[\n,]+/).map((s) => s.trim()).filter(Boolean);
  }

  const skillList  = parseSkills(inputText);
  const skillCount = skillList.length;
  const isOver     = skillCount > UNIFIED_MAX;


  // ── Export CSV ───────────────────────────────────────────────────────────
  function exportCsvResults(rows) {
    const headers = ["Original Input", "Normalized Skill", "Version", "Category", "Status"];
    const esc     = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const csv     = [headers, ...rows.map((r) => [
      r._originalInput ?? r.input ?? "",
      r.skill    ?? "",
      r.version  ?? "",
      r.category ?? "",
      r.status   ?? "",
    ])].map((row) => row.map(esc).join(",")).join("\r\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement("a");
    a.href     = url;
    a.download = `normalize-results-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
  }

  // ── Submit ───────────────────────────────────────────────────────────────
  async function handleSubmit(e) {
    if (e && e.preventDefault) e.preventDefault();
    const skills = parseSkills(inputText);
    if (skills.length === 0) {
      setValidationError("Please enter at least one skill.");
      return;
    }
    if (skills.length > UNIFIED_MAX) {
      setValidationError(`Too many skills. Maximum is ${UNIFIED_MAX}; you entered ${skills.length}.`);
      return;
    }
    setValidationError(null);
    setError(null);
    setResults(null);
    setProgress(null);
    setLoading(true);

    try {
      if (skills.length === 1) {
        // ── Single: POST /api/v1/normalize ────────────────────────────────
        const data = await normalizeSkill({ skill: skills[0], token });
        setResults(data);
      } else {
        // ── Multiple: POST /api/v1/normalize/batch ────────────────────────
        setProgress({ done: 0, total: skills.length });
        const items = await normalizeBatch({ inputs: skills, token });
        // items = [{ source_index, result }]
        // Group by source_index to handle one input → many extracted skills
        const groups = {};
        for (const item of items) {
          const si = item.source_index ?? 0;
          if (!groups[si]) groups[si] = [];
          groups[si].push({ ...item.result });
        }
        const flatRows = [];
        for (let i = 0; i < skills.length; i++) {
          if (groups[i] && groups[i].length > 0) {
            for (const r of groups[i]) {
              flatRows.push({ ...r, _originalInput: skills[i] });
            }
          } else {
            flatRows.push({
              input: skills[i], skill: null, version: null,
              category: null, description: null, status: "unresolved",
              aliases: [], _originalInput: skills[i],
            });
          }
        }
        setProgress({ done: skills.length, total: skills.length });
        setResults(flatRows);
      }
    } catch (err) {
      setError(err.message || "An unexpected error occurred.");
    } finally {
      setLoading(false);
      setProgress(null);
    }
  }

  // ── Reset ────────────────────────────────────────────────────────────────
  function handleReset() {
    setInputText("");
    setResults(null);
    setError(null);
    setValidationError(null);
    setProgress(null);
  }

  const matched    = results ? results.filter((r) => r.status === "matched").length    : 0;
  const unresolved = results ? results.filter((r) => r.status === "unresolved").length : 0;
  const failed     = results ? results.filter((r) => r.status === "failed").length     : 0;

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">Normalize Skills</h1>
          <p className="page-subtitle">Map raw skill inputs to their canonical forms.</p>
        </div>
      </div>

      {/* ── Input card ── */}
      <div className="normalize-form-card">
        <form onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <textarea
              id="unified-skill-input"
              aria-label="Skill input"
              className="batch-input-area"
              value={inputText}
              onChange={(e) => { setInputText(e.target.value); setValidationError(null); setResults(null); }}
              placeholder="Enter one or more skills..."
              rows={4}
              style={{ minHeight: "100px", maxHeight: "120px", resize: "vertical" }}
              disabled={loading}
              spellCheck={false}
              autoFocus
            />
            <span className="field-hint" style={{ marginTop: 4 }}>Separate multiple skills with commas or new lines.</span>
            {validationError && (
              <span className="field-validation-error" role="alert">{validationError}</span>
            )}
          </div>

          {/* Action buttons */}
          <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <button
              type="submit"
              className="btn-primary normalize-submit-btn"
              disabled={loading || skillCount === 0 || isOver}
            >
              {loading
                ? <><span className="spinner spinner--sm" aria-hidden="true" /> {progress ? `Processing ${progress.done} of ${progress.total}\u2026` : "Normalizing\u2026"}</>
                : "Normalize Skills"
              }
            </button>
            {(inputText || results) && !loading && (
              <button type="button" className="btn-secondary" onClick={handleReset}>Clear</button>
            )}
          </div>
        </form>
      </div>

      {/* ── Error ── */}
      {!loading && error && (
        <div className="state-error" role="alert">
          <strong>Normalization failed.</strong>
          <p>{error}</p>
          <button className="retry-btn" onClick={handleSubmit}>Try again</button>
        </div>
      )}

      {/* ── Results table ── */}
      {!loading && results && results.length > 0 && (
        <div className="normalize-results">
          <div className="batch-summary">
            <span style={{ fontWeight: 600, fontSize: 14 }}>
              {results.length} result{results.length !== 1 ? "s" : ""}
            </span>
            <span className="batch-summary-stat batch-summary-stat--matched">{matched} matched</span>
            {unresolved > 0 && <span className="batch-summary-stat batch-summary-stat--unresolved">{unresolved} unresolved</span>}
            {failed     > 0 && <span className="batch-summary-stat batch-summary-stat--failed">{failed} failed</span>}
            <button
              className="btn-secondary"
              style={{ marginLeft: "auto" }}
              onClick={() => exportCsvResults(results)}
            >
              &#8595; Export CSV
            </button>
          </div>

          <div className="table-wrapper">
            <table className="data-table" aria-label="Normalization results">
              <thead>
                <tr>
                  <th scope="col">Original Input</th>
                  <th scope="col">Normalized Skill</th>
                  <th scope="col">Version</th>
                  <th scope="col">Category</th>
                  <th scope="col">Status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {results.map((item, idx) => (
                  <NormalizeResultRow key={idx} item={item} />
                ))}
              </tbody>
            </table>
          </div>

          <div className="normalize-result-actions" style={{ marginTop: 16 }}>
            <button className="btn-secondary" onClick={handleReset}>Normalize more skills</button>
          </div>
        </div>
      )}

      {/* ── Empty result state ── */}
      {!loading && results && results.length === 0 && (
        <div className="state-empty" style={{ padding: "24px", textAlign: "center", color: "var(--color-muted)" }}>
          <p>No results returned. The input may not have contained recognizable skill phrases.</p>
          <button className="btn-secondary" style={{ marginTop: 12 }} onClick={handleReset}>Try again</button>
        </div>
      )}
    </div>
  );
}

/** Expandable row: description + alias chips in an inline detail row */
function NormalizeResultRow({ item }) {
  const [expanded, setExpanded] = useState(false);
  const hasDescription = Boolean(item.description);
  const hasAliases     = Array.isArray(item.aliases) && item.aliases.length > 0;
  const hasDetails     = hasDescription || hasAliases;
  const isFailed       = item.status === "failed";
  const displayInput   = item._originalInput ?? item.input ?? "\u2014";

  return (
    <>
      <tr>
        <td className="cell-raw">{displayInput}</td>
        <td className="cell-skill">
          {item.skill || <span className="cell-empty">—</span>}
          {item.status === "matched" && item.skill && item.aliases?.length > 0 && (
            <span className="normalize-alias-inline">
              <AliasPopover aliases={item.aliases} skillName={item.skill} />
            </span>
          )}
        </td>
        <td>{item.version ? <span className="cell-version">{item.version}</span> : <span className="cell-empty">—</span>}</td>
        <td>{item.category ? <span className="category-tag">{item.category}</span> : <span className="cell-empty">—</span>}</td>
        <td>
          {isFailed
            ? <span className="status-badge status--unresolved" title={item.error ?? undefined}>Failed</span>
            : <StatusBadge value={item.status} />
          }
        </td>
        <td className="cell-actions">
          {hasDetails && (
            <button
              className="btn-view-aliases"
              onClick={() => setExpanded((o) => !o)}
              aria-expanded={expanded}
            >
              {expanded ? "Hide" : "Details"}
            </button>
          )}
        </td>
      </tr>
      {expanded && hasDetails && (
        <tr className="row--detail">
          <td colSpan={6} style={{ padding: "10px 16px", background: "var(--color-surface-alt, #f9f7f4)" }}>
            {hasDescription && (
              <div style={{ marginBottom: hasAliases ? 10 : 0 }}>
                <strong style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.05em", color: "var(--color-muted)" }}>Description</strong>
                <p style={{ margin: "4px 0 0", fontSize: 13 }}>{item.description}</p>
              </div>
            )}
            {hasAliases && (
              <div>
                <strong style={{ fontSize: 12, textTransform: "uppercase", letterSpacing: "0.05em", color: "var(--color-muted)" }}>Aliases</strong>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 6 }}>
                  {item.aliases.map((a, i) => (
                    <span key={i} className="alias-chip">{a}</span>
                  ))}
                </div>
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}



// ══════════════════════════════════════════════════════════════════════════════
// USER MANAGEMENT PAGE  (admin only)
// ══════════════════════════════════════════════════════════════════════════════

function AddUserModal({ onSave, onClose, saving, saveError }) {
  const [form, setForm] = useState({ username: "", password: "", confirmPassword: "" });
  const [validationError, setValidationError] = useState(null);

  function handleChange(e) { setForm((prev) => ({ ...prev, [e.target.name]: e.target.value })); setValidationError(null); }

  function handleSubmit(e) {
    e.preventDefault();
    const { username, password, confirmPassword } = form;
    if (!username.trim()) { setValidationError("Username is required."); return; }
    if (username.trim().length < 3) { setValidationError("Username must be at least 3 characters."); return; }
    if (!/^[a-zA-Z0-9_.-]+$/.test(username.trim())) { setValidationError("Username may only contain letters, digits, underscores, dots, or hyphens."); return; }
    if (!password) { setValidationError("Password is required."); return; }
    if (password.length < 8) { setValidationError("Password must be at least 8 characters."); return; }
    if (password !== confirmPassword) { setValidationError("Passwords do not match."); return; }
    setValidationError(null);
    onSave({ username: username.trim(), password });
  }

  function handleBackdropClick(e) { if (e.target === e.currentTarget) onClose(); }

  return (
    <div className="modal-backdrop" onClick={handleBackdropClick} role="dialog" aria-modal="true" aria-label="Add user">
      <div className="modal-card">
        <div className="modal-header">
          <h2 className="modal-title">Add User</h2>
          <button className="modal-close" onClick={onClose} aria-label="Close">✕</button>
        </div>
        {(saveError || validationError) && (
          <div className="modal-error" role="alert">
            <strong>Could not create user.</strong> {saveError || validationError}
          </div>
        )}
        <form className="modal-form" onSubmit={handleSubmit} noValidate>
          <div className="form-field">
            <label htmlFor="new-username">Username <span className="required">*</span></label>
            <input id="new-username" name="username" type="text" value={form.username} onChange={handleChange} placeholder="e.g. jane.doe" autoComplete="off" required disabled={saving} />
            <span className="field-hint">3–50 characters; letters, digits, underscores, dots, or hyphens.</span>
          </div>
          <div className="form-field">
            <label htmlFor="new-password">Password <span className="required">*</span></label>
            <input id="new-password" name="password" type="password" value={form.password} onChange={handleChange} placeholder="At least 8 characters" autoComplete="new-password" required disabled={saving} />
          </div>
          <div className="form-field">
            <label htmlFor="new-confirm-password">Confirm Password <span className="required">*</span></label>
            <input id="new-confirm-password" name="confirmPassword" type="password" value={form.confirmPassword} onChange={handleChange} placeholder="Repeat the password" autoComplete="new-password" required disabled={saving} />
          </div>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose} disabled={saving}>Cancel</button>
            <button type="submit" className="btn-primary" disabled={saving}>{saving ? "Creating…" : "Create User"}</button>
          </div>
        </form>
      </div>
    </div>
  );
}

function UserManagementPage({ session }) {
  if (session.role !== "Admin") return <AccessDeniedPage />;
  return <UserManagementAdminPage session={session} />;
}

function UserManagementAdminPage({ session }) {
  const [users, setUsers]       = useState([]);
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [saving, setSaving]     = useState(false);
  const [saveError, setSaveError] = useState(null);
  const [successMsg, setSuccessMsg] = useState(null);
  const [deleteError, setDeleteError] = useState(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data = await apiRequest("/api/v1/organizations/me/users", { token: session.token });
      setUsers(data.items ?? []);
    } catch (err) {
      setError(err.message || "Could not load users.");
    } finally {
      setLoading(false);
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { load(); }, [load]);

  // Auto-dismiss success message
  useEffect(() => {
    if (!successMsg) return;
    const t = setTimeout(() => setSuccessMsg(null), 3500);
    return () => clearTimeout(t);
  }, [successMsg]);

  async function handleCreateUser(formData) {
    setSaving(true); setSaveError(null);
    try {
      await apiRequest("/api/v1/organizations/me/users", {
        method: "POST",
        token: session.token,
        body: JSON.stringify({ username: formData.username, password: formData.password }),
      });
      setModalOpen(false);
      setSuccessMsg(`User "${formData.username}" created successfully.`);
      load();
    } catch (err) {
      setSaveError(err.message || "Could not create user.");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteUser(user) {
    setDeleteError(null);
    if (!window.confirm(`Delete user "${user.username}"? This action cannot be undone.`)) return;
    try {
      await apiRequest(`/api/v1/organizations/me/users/${user.id}`, {
        method: "DELETE",
        token: session.token,
      });
      setSuccessMsg(`User "${user.username}" deleted.`);
      load();
    } catch (err) {
      setDeleteError(err.message || "Delete failed.");
    }
  }

  function displayRole(role) {
    if (role === "org_admin") return "Admin";
    return "User";
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1 className="page-title">User Management</h1>
          <p className="page-subtitle">
            Manage members of <strong>{session.orgName}</strong>.&ensp;
            {!loading && !error && <span>{users.length} {users.length === 1 ? "user" : "users"}</span>}
          </p>
        </div>
        <button className="btn-primary" onClick={() => { setSaveError(null); setModalOpen(true); }}>+ Add User</button>
      </div>

      {successMsg && (
        <div className="state-success" role="status" aria-live="polite">{successMsg}</div>
      )}
      {deleteError && (
        <div className="state-error" role="alert"><strong>Delete failed.</strong><p>{deleteError}</p></div>
      )}
      {loading && <div className="state-loading" aria-live="polite"><span className="spinner" aria-hidden="true" />Loading users…</div>}
      {!loading && error && (
        <div className="state-error" role="alert">
          <strong>Could not load users.</strong><p>{error}</p>
          <button className="retry-btn" onClick={load}>Try again</button>
        </div>
      )}
      {!loading && !error && (
        users.length === 0
          ? (
            <div className="table-empty">
              <p>No users found. Use the "Add User" button to create one.</p>
            </div>
          )
          : (
            <div className="table-wrapper">
              <table className="data-table" aria-label="Organization users">
                <thead>
                  <tr>
                    <th scope="col">Username</th>
                    <th scope="col">Role</th>
                    <th scope="col"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((user) => (
                    <tr key={user.id}>
                      <td className="cell-skill">{user.username}</td>
                      <td>
                        <span className={`role-badge role-badge--${user.role === "org_admin" ? "admin" : "user"}`}>
                          {displayRole(user.role)}
                        </span>
                      </td>
                      <td className="cell-actions">
                        {user.id === session.userId
                          ? <span className="cell-empty" title="You cannot delete your own account">You</span>
                          : (
                            <button
                              className="action-btn action-btn--delete"
                              onClick={() => handleDeleteUser(user)}
                              aria-label={`Delete ${user.username}`}
                            >
                              Delete
                            </button>
                          )
                        }
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
      )}
      {modalOpen && (
        <AddUserModal
          onSave={handleCreateUser}
          onClose={() => { setModalOpen(false); setSaveError(null); }}
          saving={saving}
          saveError={saveError}
        />
      )}
    </div>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// ══════════════════════════════════════════════════════════════════════════════
// SKILLS PAGE  (tabbed wrapper — Main Catalogue + Organization Skills)
// ══════════════════════════════════════════════════════════════════════════════
function SkillsPage({ session }) {
  const [activeTab, setActiveTab] = useState("catalog");

  return (
    <>
      {/* Tab bar — lives outside the child .page so it stacks neatly above */}
      <div className="skills-tabs" role="tablist" aria-label="Skills sections">
        <button
          role="tab"
          id="tab-catalog"
          aria-controls="tabpanel-catalog"
          aria-selected={activeTab === "catalog"}
          className={`skills-tab ${activeTab === "catalog" ? "skills-tab--active" : ""}`}
          onClick={() => setActiveTab("catalog")}
        >
          Main Catalogue
        </button>
        <button
          role="tab"
          id="tab-org-skills"
          aria-controls="tabpanel-org-skills"
          aria-selected={activeTab === "org-skills"}
          className={`skills-tab ${activeTab === "org-skills" ? "skills-tab--active" : ""}`}
          onClick={() => setActiveTab("org-skills")}
        >
          Organization Skills
        </button>
      </div>

      {/* Only the active panel is mounted/rendered */}
      {activeTab === "catalog"    && <CatalogPage   session={session} />}
      {activeTab === "org-skills" && <OrgSkillsPage session={session} />}
    </>
  );
}

// SIDEBAR
// ══════════════════════════════════════════════════════════════════════════════
function Sidebar({ session, activePage, onNavigate, onSignOut }) {
  const visibleNav = NAV_ITEMS.filter((item) => !item.adminOnly || session.role === "Admin");
  return (
    <aside className="sidebar">
      <div className="sidebar-brand"><div className="brand-icon">S</div><span className="brand-name">skillbase</span></div>
      <nav className="sidebar-nav" aria-label="Main navigation">
        <ul role="list">
          {visibleNav.map((item) => (
            <li key={item.id}>
              <button className={`nav-item ${activePage === item.id ? "nav-item--active" : ""}`} onClick={() => onNavigate(item.id)} aria-current={activePage === item.id ? "page" : undefined}>
                <NavIcon id={item.id} />{item.label}
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="sidebar-profile">
        <div className="profile-row">
          <div className="profile-avatar" aria-hidden="true">{session.username[0].toUpperCase()}</div>
          <div className="profile-info">
            <span className="profile-username">{session.username}</span>
            <span className={`role-badge role-badge--${session.role.toLowerCase()}`}>{session.role}</span>
          </div>
        </div>
        <p className="profile-org">{session.orgName}<span className="profile-org-id"> ({session.orgId})</span></p>
        <button className="sign-out-btn" onClick={onSignOut}>Sign out</button>
      </div>
    </aside>
  );
}

function NavIcon({ id }) {
  const icons = {
    skills:       (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" /><rect x="14" y="3" width="7" height="7" /><rect x="14" y="14" width="7" height="7" /><rect x="3" y="14" width="7" height="7" /></svg>),
    catalog:      (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" /><rect x="14" y="3" width="7" height="7" /><rect x="14" y="14" width="7" height="7" /><rect x="3" y="14" width="7" height="7" /></svg>),
    "org-skills": (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M23 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></svg>),
    unresolved:   (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" /></svg>),
    normalize:    (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" /></svg>),
    output:       (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12" /></svg>),
    users:        (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>),
    "llm-config": (<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14M16.24 7.76a6 6 0 0 1 0 8.49M4.93 4.93a10 10 0 0 0 0 14.14M7.76 7.76a6 6 0 0 0 0 8.49"/></svg>),
  };
  return icons[id] ?? null;
}

// ══════════════════════════════════════════════════════════════════════════════
// PAGE ROUTER
// ══════════════════════════════════════════════════════════════════════════════
function PageRouter({ pageId, session, outputCache, setOutputCache }) {
  if (pageId === "skills")      return <SkillsPage session={session} />;
  if (pageId === "catalog")     return <CatalogPage session={session} />;
  if (pageId === "org-skills")  return <OrgSkillsPage session={session} />;
  if (pageId === "unresolved")  return <UnresolvedPage session={session} />;
  if (pageId === "normalize")   return <NormalizeSkillPage token={session.token} />;
  if (pageId === "output")      return <OutputPage session={session} outputCache={outputCache} setOutputCache={setOutputCache} />;
  if (pageId === "users")       return <UserManagementPage session={session} />;
  if (pageId === "llm-config")  return <LLMConfigPage session={session} />;
  return null;
}


// Registration form component (used on the login page)
function RegisterForm({ onSuccess, onCancel }) {
  const [form, setForm] = useState({ organization_name: "", username: "", password: "", confirmPassword: "" });
  const [loading, setLoading]   = useState(false);
  const [error, setError]       = useState(null);
  const [validationError, setValidationError] = useState(null);

  function handleChange(e) {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    setValidationError(null);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    const { organization_name, username, password, confirmPassword } = form;

    // Client-side validation
    if (!organization_name.trim() || organization_name.trim().length < 2) {
      setValidationError("Organization name must be at least 2 characters."); return;
    }
    if (!username.trim() || username.trim().length < 3) {
      setValidationError("Username must be at least 3 characters."); return;
    }
    if (!/^[a-zA-Z0-9_.-]+$/.test(username.trim())) {
      setValidationError("Username may only contain letters, digits, underscores, dots, or hyphens."); return;
    }
    if (password.length < 8) {
      setValidationError("Password must be at least 8 characters."); return;
    }
    if (password !== confirmPassword) {
      setValidationError("Passwords do not match."); return;
    }

    setValidationError(null); setError(null); setLoading(true);
    try {
      await apiRequest("/api/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({
          organization_name: organization_name.trim(),
          username: username.trim(),
          password,
        }),
      });
      onSuccess(username.trim());
    } catch (err) {
      setError(err.message || "Registration failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      <label htmlFor="reg-orgname">Organization Name</label>
      <input
        id="reg-orgname"
        name="organization_name"
        type="text"
        placeholder="e.g. Acme Corp"
        value={form.organization_name}
        onChange={handleChange}
        autoComplete="organization"
        required
        disabled={loading}
      />
      <label htmlFor="reg-username">Admin Username</label>
      <input
        id="reg-username"
        name="username"
        type="text"
        placeholder="Choose a username"
        value={form.username}
        onChange={handleChange}
        autoComplete="username"
        required
        disabled={loading}
      />
      <label htmlFor="reg-password">Password</label>
      <input
        id="reg-password"
        name="password"
        type="password"
        placeholder="At least 8 characters"
        value={form.password}
        onChange={handleChange}
        autoComplete="new-password"
        required
        disabled={loading}
      />
      <label htmlFor="reg-confirm">Confirm Password</label>
      <input
        id="reg-confirm"
        name="confirmPassword"
        type="password"
        placeholder="Repeat your password"
        value={form.confirmPassword}
        onChange={handleChange}
        autoComplete="new-password"
        required
        disabled={loading}
      />
      {(validationError || error) && (
        <div className="state-error" role="alert" style={{ marginBottom: "16px" }}>
          <strong>{validationError ? "Please fix the following:" : "Registration failed."}</strong>
          <p>{validationError || error}</p>
        </div>
      )}
      <button className="login-button" type="submit" disabled={loading}>
        {loading ? "Creating account…" : "Create Account"}
      </button>
      <div className="login-footer">
        Already have an account?{" "}
        <button type="button" className="login-toggle-btn" onClick={onCancel} disabled={loading}>
          Sign in
        </button>
      </div>
    </form>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
// MAIN APP
// ══════════════════════════════════════════════════════════════════════════════
function App() {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [session, setSession] = useState(null);
  const [activePage, setActivePage] = useState("normalize");
  const [loginLoading, setLoginLoading] = useState(false);
  const [loginError, setLoginError] = useState(null);
  const [showRegister, setShowRegister] = useState(false);
  const [registerSuccess, setRegisterSuccess] = useState(null);
  // Lifted state for OutputPage cache — persists across navigations.
  const [outputCache, setOutputCache] = useState({ items: [], total: 0 });

  async function handleLogin(event) {
    event.preventDefault();
    setLoginError(null);
    setLoginLoading(true);
    try {
      // Unified login: one endpoint for all roles.
      // The backend returns user_type so we can route without decoding the JWT.
      const auth = await apiRequest("/api/v1/auth/unified-login", {
        method: "POST",
        body: JSON.stringify({ username: username.trim(), password }),
      });
      if (!auth.access_token) throw new Error("Login succeeded but the backend did not return an access token.");

      if (auth.user_type === "super_admin") {
        // Store the SA token in sessionStorage (same key the SA app uses).
        // Then redirect to the SA app via hash navigation.
        // The SA app's RequireAuth reads sessionStorage("sa_token") and will
        // find it set, so it won't redirect back to the SA login page.
        sessionStorage.setItem("sa_token", auth.access_token);
        // Navigate to the SA app. We use replaceState so the org login page
        // is not in the browser history after the redirect.
        window.history.replaceState(null, "", "/super-admin");
        window.location.hash = "/super-admin/dashboard";
        // Force a full re-render of Root so isSuperAdminRoute() returns true
        // and the lazy SA chunk is loaded.
        window.location.reload();
        return; // Do not update org session state
      }

      // Org user (org_admin or org_user) — existing flow.
      const user = await apiRequest("/api/v1/auth/me", { token: auth.access_token });
      setSession(makeSession(user, auth.access_token));
      setPassword("");
      setActivePage("normalize");
    } catch (err) {
      setLoginError(err.message || "Sign-in failed. Check your username and password.");
    } finally {
      setLoginLoading(false);
    }
  }

  function handleSignOut() {
    setSession(null);
    setUsername("");
    setPassword("");
    setLoginError(null);
    setShowRegister(false);
    setRegisterSuccess(null);
    setActivePage("normalize");
    setOutputCache({ items: [], total: 0 });
  }

  if (session === null) {
    return (
      <main className="login-page">
        <section className="login-card">
          <div className="brand"><div className="brand-icon">S</div><span>skillbase</span></div>
          {showRegister ? (
            <>
              <div className="login-heading"><h1>Create Account</h1><p>Register your organisation and admin account.</p></div>
              <RegisterForm
                onSuccess={(uname) => { setShowRegister(false); setRegisterSuccess(`Account created! Sign in as "${uname}".`); }}
                onCancel={() => { setShowRegister(false); setRegisterSuccess(null); }}
              />
            </>
          ) : (
            <>
              <div className="login-heading"><h1>Welcome back</h1><p>Sign in to your workspace.</p></div>
              {registerSuccess && <div className="state-success" role="status" style={{ marginBottom: "16px" }}>{registerSuccess}</div>}
              <form onSubmit={handleLogin}>
                <label htmlFor="username">Username</label>
                <input id="username" type="text" placeholder="Enter your username" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required disabled={loginLoading} />
                <label htmlFor="password">Password</label>
                <div className="password-input">
                  <input id="password" type={showPassword ? "text" : "password"} placeholder="Enter your password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required disabled={loginLoading} />
                  <button type="button" className="show-password" onClick={() => setShowPassword(!showPassword)} disabled={loginLoading}>{showPassword ? "Hide" : "Show"}</button>
                </div>
                {loginError && <div className="state-error" role="alert"><strong>Sign-in failed.</strong><p>{loginError}</p></div>}
                <button className="login-button" type="submit" disabled={loginLoading}>{loginLoading ? "Signing in…" : "Sign in"}</button>
              </form>
              <div className="login-footer">
                New organisation?{" "}
                <button type="button" className="login-toggle-btn" onClick={() => { setShowRegister(true); setLoginError(null); setRegisterSuccess(null); }}>
                  Create an account
                </button>
              </div>
            </>
          )}
        </section>
      </main>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar session={session} activePage={activePage} onNavigate={setActivePage} onSignOut={handleSignOut} />
      <main className="app-main">
        <PageRouter pageId={activePage} session={session} outputCache={outputCache} setOutputCache={setOutputCache} />
      </main>
    </div>
  );
}

export default App;
