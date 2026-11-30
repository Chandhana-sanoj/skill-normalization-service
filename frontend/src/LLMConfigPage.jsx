// src/LLMConfigPage.jsx
// LLM Configuration page for Organization Admins.
//
// Endpoints:
//   GET  /api/v1/llm/system-default   → { provider, model }
//   GET  /api/v1/llm/config           → { configured, config, system_default }
//   PUT  /api/v1/llm/config
//   DELETE /api/v1/llm/config         → reset to system default
//   POST /api/v1/llm/verify           → { status, message, model }
//   POST /api/v1/llm/models           → { models: [{id, name, provider,
//                                         lifecycle, compatibility, json_mode,
//                                         recommended?, size?, modified_at?}] }
//   GET  /api/v1/llm/history
//
// Model status fields
//   lifecycle:      available | preview | deprecated | shutdown | unknown
//   compatibility:  compatible | incompatible | unknown
//   json_mode:      true | false | null
//
// No API keys are stored in React state beyond the current editing session.
// Keys are cleared from state immediately after a successful save.

import { useState, useEffect, useCallback, useRef } from "react";
import "./llm-config.css";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function apiReq(path, { token, ...opts } = {}) {
  const headers = {
    Accept: "application/json",
    ...(opts.body ? { "Content-Type": "application/json" } : {}),
    ...opts.headers,
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...opts, headers });
  } catch {
    throw new Error("Cannot reach the backend. Check that the server is running.");
  }
  const ct = res.headers.get("content-type") || "";
  const data = ct.includes("application/json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail =
      typeof data === "object" && data !== null
        ? data.detail || data.message
        : data;
    throw new Error(
      detail
        ? typeof detail === "string"
          ? detail
          : JSON.stringify(detail)
        : `Request failed (${res.status}).`
    );
  }
  return data;
}

// Map verify status codes → concise human-readable prefixes shown in the UI.
// The backend already sanitises message text; we add a short action hint.
const VERIFY_STATUS_LABELS = {
  invalid:          "Check your API key and try again.",
  rate_limited:     "Too many requests. Please try again later.",
  timeout:          "The provider took too long to respond. Try again.",
  unavailable:      "Unable to connect to the provider.",
  unable_to_verify: "Verification could not be completed. Try again.",
};

/**
 * Returns a clean, user-facing string for a failed verification result or a
 * raw error string from the network layer.  Never surfaces JSON blobs or key
 * fragments.
 */
function friendlyVerifyMessage(verifyResult) {
  if (!verifyResult) return "";
  const status = verifyResult.status;
  if (status === "verified") return "";
  const label = VERIFY_STATUS_LABELS[status];
  if (label) return label;
  // Fall back to the already-sanitised backend message.
  return verifyResult.message || "Verification failed.";
}

/**
 * Sanitise an error string thrown by apiReq() so raw JSON objects are never
 * shown to the admin.  Returns a clean sentence.
 */
function sanitiseErrorMessage(raw) {
  if (!raw) return "An unexpected error occurred.";
  // If the message still looks like a JSON object (starts with {), extract detail.
  if (raw.trim().startsWith("{")) {
    try {
      const parsed = JSON.parse(raw);
      const inner = parsed.message || parsed.detail || parsed.error;
      if (inner && typeof inner === "string") return inner;
      if (inner && typeof inner === "object") {
        const deeper = inner.message || inner.detail;
        if (deeper && typeof deeper === "string") return deeper;
      }
    } catch { /* fall through */ }
    return "The provider rejected the configuration. Verify your settings and try again.";
  }
  return raw;
}

// ── Provider definitions ───────────────────────────────────────────────────────
const PROVIDERS = [
  { value: "groq",      label: "Groq",                       needsKey: true,  needsUrl: false, keyOptional: false },
  { value: "openai",    label: "OpenAI",                     needsKey: true,  needsUrl: false, keyOptional: false },
  { value: "gemini",    label: "Google Gemini",              needsKey: true,  needsUrl: false, keyOptional: false },
  { value: "anthropic", label: "Anthropic",                  needsKey: true,  needsUrl: false, keyOptional: false },
  { value: "ollama",    label: "Ollama",                     needsKey: false, needsUrl: true,  keyOptional: false },
  { value: "custom",    label: "Custom (OpenAI-compatible)", needsKey: false, needsUrl: true,  keyOptional: true  },
];

function getProvider(value) {
  return PROVIDERS.find((p) => p.value === value) ?? PROVIDERS[0];
}

function formatDateTime(isoStr) {
  if (!isoStr) return "—";
  try {
    return new Date(isoStr).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  } catch { return isoStr; }
}

function providerLabel(val) {
  return PROVIDERS.find((p) => p.value === val)?.label ?? val ?? "—";
}

// ── Shared UI ─────────────────────────────────────────────────────────────────
function StatusChip({ status }) {
  const map = {
    verified:   { cls: "llm-chip--verified",   label: "Verified" },
    unverified: { cls: "llm-chip--unverified", label: "Unverified" },
    failed:     { cls: "llm-chip--failed",     label: "Failed" },
  };
  const { cls = "llm-chip--unverified", label = status ?? "—" } = map[status] ?? {};
  return <span className={`llm-chip ${cls}`}>{label}</span>;
}

// ── Model selector ────────────────────────────────────────────────────────────
function ModelSelector({ provider, apiKey, baseUrl, model, onChange, savedConfig, token, disabled }) {
  const [models, setModels]         = useState([]);
  const [loading, setLoading]       = useState(false);
  const [fetchError, setFetchError] = useState(null);
  const [open, setOpen]             = useState(false);
  const [search, setSearch]         = useState(model || "");
  const wrapperRef = useRef(null);

  // Keep search text in sync with external model value when it changes via reset/load
  useEffect(() => { setSearch(model || ""); }, [model]);

  // Close dropdown on outside click
  useEffect(() => {
    function onOutside(e) {
      if (wrapperRef.current && !wrapperRef.current.contains(e.target)) setOpen(false);
    }
    document.addEventListener("mousedown", onOutside);
    return () => document.removeEventListener("mousedown", onOutside);
  }, []);

  const fetchModels = useCallback(async () => {
    setLoading(true); setFetchError(null); setModels([]);
    try {
      const body = { provider };
      // Only include api_key if the user typed one (don't send saved key)
      if (apiKey && apiKey.trim()) body.api_key = apiKey.trim();
      if (baseUrl && baseUrl.trim()) body.base_url = baseUrl.trim();
      const data = await apiReq("/api/v1/llm/models", {
        method: "POST",
        body: JSON.stringify(body),
        token,
      });
      setModels(data.models ?? []);
    } catch (e) {
      setFetchError(e.message);
    } finally {
      setLoading(false);
    }
  }, [provider, apiKey, baseUrl, token]);

  // Auto-fetch when provider changes (and has connection details or is Groq default)
  useEffect(() => {
    setModels([]); setFetchError(null);
    const provDef = getProvider(provider);
    // Auto-fetch if: Groq (uses system key), or user has entered key/url, or saved config already has key
    const hasKey = !!(apiKey && apiKey.trim()) || !!(savedConfig?.has_api_key && savedConfig?.provider === provider);
    const hasUrl = !!(baseUrl && baseUrl.trim());
    const autoFetch =
      provider === "groq" ||
      (!provDef.needsKey && !provDef.needsUrl) ||
      (provDef.needsKey && hasKey) ||
      (provDef.needsUrl && hasUrl);
    if (autoFetch) fetchModels();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [provider]);

  const filtered = search.trim()
    ? models.filter(
        (m) =>
          m.id.toLowerCase().includes(search.trim().toLowerCase()) ||
          (m.name && m.name.toLowerCase().includes(search.trim().toLowerCase()))
      )
    : models;

  function handleInputChange(e) {
    setSearch(e.target.value);
    onChange(e.target.value);
    setOpen(true);
  }

  function handleSelect(id) {
    setSearch(id);
    onChange(id);
    setOpen(false);
  }

  // ── Model status badges ────────────────────────────────────────────────────
  function LifecycleBadge({ lifecycle }) {
    if (!lifecycle || lifecycle === "available") return null;
    const map = {
      preview:    { cls: "llm-badge--preview",    label: "Preview" },
      deprecated: { cls: "llm-badge--deprecated", label: "Deprecated" },
      shutdown:   { cls: "llm-badge--deprecated", label: "Shutdown" },
      unknown:    { cls: "llm-badge--unknown",     label: "Unknown" },
    };
    const { cls = "llm-badge--unknown", label = lifecycle } = map[lifecycle] ?? {};
    return <span className={`llm-badge ${cls}`}>{label}</span>;
  }

  function CompatibilityBadge({ compatibility, jsonMode }) {
    if (compatibility === "compatible") return null; // don't clutter happy path
    if (compatibility === "incompatible") {
      return <span className="llm-badge llm-badge--deprecated">Incompatible</span>;
    }
    if (compatibility === "unknown") {
      return <span className="llm-badge llm-badge--unknown" title="Capability cannot be confirmed from provider metadata">Cap. unknown</span>;
    }
    return null;
  }

  return (
    <div className="llm-model-wrapper" ref={wrapperRef}>
      <input
        type="text"
        className="llm-model-search"
        placeholder="Search or type model ID…"
        value={search}
        onChange={handleInputChange}
        onFocus={() => { if (models.length > 0) setOpen(true); }}
        disabled={disabled}
        autoComplete="off"
      />
      {open && !loading && filtered.length > 0 && (
        <div className="llm-model-dropdown">
          {filtered.map((m) => (
            <div
              key={m.id}
              className={`llm-model-option${m.id === model ? " llm-model-option--active" : ""}`}
              onMouseDown={() => handleSelect(m.id)}
            >
              <div className="llm-model-option-top">
                <span>{m.name && m.name !== m.id ? m.name : m.id}</span>
                <span className="llm-model-option-badges">
                  <LifecycleBadge lifecycle={m.lifecycle} />
                  <CompatibilityBadge compatibility={m.compatibility} jsonMode={m.json_mode} />
                </span>
              </div>
              {m.name && m.name !== m.id && (
                <div className="llm-model-option-id">{m.id}</div>
              )}
            </div>
          ))}
        </div>
      )}
      {open && !loading && search.trim() && filtered.length === 0 && models.length > 0 && (
        <div className="llm-model-dropdown">
          <div className="llm-model-no-results">No matching models. Press Enter to use &ldquo;{search}&rdquo;.</div>
        </div>
      )}
      <div className="llm-model-status">
        {loading && (
          <><span className="spinner" style={{ width: 11, height: 11, flexShrink: 0 }} />Loading models…</>
        )}
        {!loading && fetchError && (
          <span style={{ color: "var(--color-accent)" }}>
            Model list unavailable — type manually.&nbsp;
            <button className="llm-model-refresh" onClick={fetchModels} disabled={disabled}>Retry</button>
          </span>
        )}
        {!loading && !fetchError && models.length > 0 && (
          <>
            <span>{models.length} model{models.length !== 1 ? "s" : ""} available.</span>
            <button className="llm-model-refresh" onClick={fetchModels} disabled={disabled || loading}>Refresh</button>
          </>
        )}
        {!loading && !fetchError && models.length === 0 && (
          <>
            <span>No models loaded.</span>
            <button className="llm-model-refresh" onClick={fetchModels} disabled={disabled || loading}>Load models</button>
          </>
        )}
      </div>
    </div>
  );
}

// ── LLM Config Page ───────────────────────────────────────────────────────────
export default function LLMConfigPage({ session }) {
  const token = session?.token;

  // ── loaded config ──────────────────────────────────────────────────────────
  const [config, setConfig]           = useState(null);
  const [configured, setConfigured]   = useState(false);
  const [systemDefault, setSystemDefault] = useState(null); // { provider, model }
  const [configLoading, setConfigLoading] = useState(true);
  const [configError, setConfigError]     = useState(null);

  // ── form ──────────────────────────────────────────────────────────────────
  const [provider, setProvider] = useState("groq");
  const [model, setModel]       = useState("");
  const [apiKey, setApiKey]     = useState("");
  const [baseUrl, setBaseUrl]   = useState("");
  const [reason, setReason]     = useState("");

  // ── verify ─────────────────────────────────────────────────────────────────
  const [verifying, setVerifying]       = useState(false);
  const [verifyResult, setVerifyResult] = useState(null);
  const [verifyError, setVerifyError]   = useState(null);

  // ── save ──────────────────────────────────────────────────────────────────
  const [saving, setSaving]         = useState(false);
  const [saveSuccess, setSaveSuccess] = useState(null);
  const [saveError, setSaveError]     = useState(null);

  // ── reset ─────────────────────────────────────────────────────────────────
  const [confirmReset, setConfirmReset] = useState(false);
  const [resetting, setResetting]       = useState(false);
  const [resetError, setResetError]     = useState(null);

  // ── history ────────────────────────────────────────────────────────────────
  const [history, setHistory]               = useState([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [historyError, setHistoryError]     = useState(null);

  const loadConfig = useCallback(() => {
    setConfigLoading(true); setConfigError(null);
    apiReq("/api/v1/llm/config", { token })
      .then((d) => {
        setConfigured(d.configured ?? false);
        setConfig(d.config ?? null);
        if (d.system_default) setSystemDefault(d.system_default);
        if (d.config) {
          setProvider(d.config.provider ?? "groq");
          setModel(d.config.model ?? "");
          setBaseUrl(d.config.base_url ?? "");
          setApiKey("");
        }
      })
      .catch((e) => setConfigError(e.message))
      .finally(() => setConfigLoading(false));
  }, [token]);

  const loadHistory = useCallback(() => {
    setHistoryLoading(true); setHistoryError(null);
    apiReq("/api/v1/llm/history", { token })
      .then((d) => setHistory(d.history ?? []))
      .catch((e) => setHistoryError(e.message))
      .finally(() => setHistoryLoading(false));
  }, [token]);

  useEffect(() => { loadConfig(); loadHistory(); }, [loadConfig, loadHistory]);

  function markDirty() {
    setVerifyResult(null); setVerifyError(null);
    setSaveSuccess(null); setSaveError(null); setResetError(null);
  }

  function handleProviderChange(e) {
    setProvider(e.target.value); setApiKey(""); setBaseUrl(""); setModel(""); markDirty();
  }

  const providerDef = getProvider(provider);

  function validate() {
    if (!provider) return "Please select a provider.";
    if (!model.trim()) return "Model is required.";
    if (providerDef.needsKey && !providerDef.keyOptional) {
      const hasExisting = config && config.has_api_key && config.provider === provider;
      if (!hasExisting && !apiKey.trim()) return `An API key is required for ${providerDef.label}.`;
    }
    if (provider === "ollama" && !baseUrl.trim()) return "Base URL is required for Ollama.";
    return null;
  }

  function buildPayload() {
    const p = { provider, model: model.trim(), base_url: baseUrl.trim() || null };
    if (apiKey.trim()) p.api_key = apiKey.trim();
    if (reason.trim()) p.reason = reason.trim();
    return p;
  }

  async function handleVerify(e) {
    e.preventDefault();
    const err = validate();
    if (err) { setVerifyError(err); return; }
    setVerifying(true); setVerifyResult(null); setVerifyError(null); setSaveSuccess(null);
    try {
      const res = await apiReq("/api/v1/llm/verify", {
        method: "POST", body: JSON.stringify(buildPayload()), token,
      });
      setVerifyResult(res);
    } catch (err) {
      setVerifyError(err.message);
    } finally {
      setVerifying(false);
    }
  }

  async function handleSave(e) {
    e.preventDefault();
    const err = validate();
    if (err) { setSaveError(err); return; }
    setSaving(true); setSaveError(null); setSaveSuccess(null);
    try {
      await apiReq("/api/v1/llm/config", {
        method: "PUT", body: JSON.stringify(buildPayload()), token,
      });
      setSaveSuccess("LLM configuration saved and activated successfully.");
      setApiKey(""); // clear key from memory immediately
      setReason("");  // clear reason after save
      loadConfig(); loadHistory();
    } catch (err) {
      setSaveError(sanitiseErrorMessage(err.message));
    } finally {
      setSaving(false);
    }
  }

  async function handleReset() {
    setResetting(true); setResetError(null);
    try {
      await apiReq("/api/v1/llm/config", { method: "DELETE", token });
      setConfirmReset(false);
      setApiKey(""); setModel(""); setBaseUrl(""); setProvider("groq");
      setVerifyResult(null); setVerifyError(null); setSaveSuccess(null); setSaveError(null);
      loadConfig(); loadHistory();
    } catch (err) {
      setResetError(err.message);
    } finally {
      setResetting(false);
    }
  }

  const verifiedOk = verifyResult && verifyResult.status === "verified";
  const verifyFailed = verifyResult && verifyResult.status !== "verified";
  const busy = verifying || saving || resetting;
  const isUsingDefault = !configured;

  if (!session || session.role !== "Admin") {
    return (
      <div className="page">
        <div className="state-error" role="alert">
          <strong>Access denied.</strong>
          <p>Only organization admins can manage LLM configuration.</p>
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      {/* ── Page header ── */}
      <div className="page-header">
        <div>
          <h1 className="page-title">LLM Configuration</h1>
          <p className="page-subtitle">
            Configure the LLM provider {session.orgName} uses for skill normalization.
          </p>
        </div>
      </div>

      {/* ── Loading / error ── */}
      {configLoading && <div className="state-loading"><span className="spinner" />Loading configuration…</div>}
      {!configLoading && configError && (
        <div className="state-error" role="alert">
          <strong>Could not load configuration.</strong>
          <p>{configError}</p>
          <button className="retry-btn" onClick={loadConfig}>Retry</button>
        </div>
      )}

      {!configLoading && !configError && (
        <>
          {/* ── System Default panel ── */}
          <div className="llm-default-panel">
            <div className="llm-default-info">
              <span className="llm-default-label">System Default</span>
              <span className="llm-chip llm-chip--system">Groq</span>
              <span className="llm-default-model">{systemDefault?.model ?? "openai/gpt-oss-120b"}</span>
              {isUsingDefault && <span className="llm-chip llm-chip--active">Active</span>}
            </div>
            {!isUsingDefault && (
              <button
                className="llm-reset-btn"
                onClick={() => setConfirmReset(true)}
                disabled={busy}
                type="button"
              >
                Use System Default (Groq)
              </button>
            )}
            {isUsingDefault && (
              <span style={{ fontSize: 12, color: "var(--color-muted)", fontStyle: "italic" }}>
                Using system default — no custom configuration needed.
              </span>
            )}
          </div>

          {/* ── Confirm reset dialog ── */}
          {confirmReset && (
            <div className="modal-backdrop" role="dialog" aria-modal="true">
              <div className="modal" style={{ maxWidth: 420 }}>
                <div className="modal-header">
                  <h2 className="modal-title">Reset to System Default?</h2>
                </div>
                <div className="modal-body">
                  <p style={{ fontSize: 13.5, lineHeight: 1.55, color: "var(--color-text)", margin: 0 }}>
                    This will remove your custom LLM configuration. The system will fall back to the
                    default Groq provider. This action is recorded in the configuration history.
                  </p>
                  {resetError && <div className="llm-inline-error" role="alert" style={{ marginTop: 12 }}>{resetError}</div>}
                </div>
                <div className="modal-actions">
                  <button className="btn-secondary" onClick={() => { setConfirmReset(false); setResetError(null); }} disabled={resetting}>
                    Cancel
                  </button>
                  <button className="btn-primary" onClick={handleReset} disabled={resetting}>
                    {resetting ? <><span className="spinner" style={{ width: 12, height: 12, marginRight: 6, borderTopColor: "#fff" }} />Resetting…</> : "Confirm Reset"}
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* ── Current config status ── */}
          {configured && config && (
            <div className="llm-status-bar">
              <span className="llm-status-label">Current:</span>
              <strong>{providerLabel(config.provider)}</strong>
              <span className="llm-status-sep">·</span>
              <span className="llm-status-model">{config.model}</span>
              <StatusChip status={config.verification_status} />
              {config.is_enabled && <span className="llm-chip llm-chip--active">Active</span>}
              {config.has_api_key && <span className="llm-chip llm-chip--key">API key configured</span>}
            </div>
          )}

          {/* ── Provider Configuration ── */}
          <form onSubmit={handleSave} noValidate>
            <div className="llm-section">
              <h2 className="llm-section-title">Provider Configuration</h2>

              {/* Provider + Model side by side */}
              <div className="llm-grid-2">
                <div className="form-field">
                  <label htmlFor="llm-provider">
                    Provider <span className="required">*</span>
                  </label>
                  <select
                    id="llm-provider"
                    className="llm-select"
                    value={provider}
                    onChange={handleProviderChange}
                    disabled={busy}
                  >
                    {PROVIDERS.map((p) => (
                      <option key={p.value} value={p.value}>{p.label}</option>
                    ))}
                  </select>
                </div>

                <div className="form-field">
                  <label htmlFor="llm-model-search">
                    Model <span className="required">*</span>
                  </label>
                  <ModelSelector
                    provider={provider}
                    apiKey={apiKey}
                    baseUrl={baseUrl}
                    model={model}
                    onChange={(v) => { setModel(v); markDirty(); }}
                    savedConfig={config}
                    token={token}
                    disabled={busy}
                  />
                </div>
              </div>

              {/* API Key */}
              {providerDef.needsKey && (
                <div className="form-field">
                  <label htmlFor="llm-api-key">
                    API Key
                    {!providerDef.keyOptional && <span className="required"> *</span>}
                  </label>
                  {config?.has_api_key && config?.provider === provider && (
                    <div className="llm-key-status">
                      <span className="llm-chip llm-chip--key">API key configured</span>
                      <span className="llm-key-hint">Leave blank to keep existing. Enter a new key to replace it.</span>
                    </div>
                  )}
                  <input
                    id="llm-api-key"
                    type="password"
                    placeholder={
                      config?.has_api_key && config?.provider === provider
                        ? "Enter new key to replace existing…"
                        : "Enter your API key…"
                    }
                    value={apiKey}
                    onChange={(e) => { setApiKey(e.target.value); markDirty(); }}
                    disabled={busy}
                    autoComplete="new-password"
                  />
                </div>
              )}

              {/* Base URL */}
              {providerDef.needsUrl && (
                <div className="form-field">
                  <label htmlFor="llm-base-url">
                    Base URL
                    {provider === "ollama" && <span className="required"> *</span>}
                  </label>
                  <input
                    id="llm-base-url"
                    type="url"
                    placeholder={provider === "ollama" ? "http://localhost:11434" : "https://your-endpoint/v1"}
                    value={baseUrl}
                    onChange={(e) => { setBaseUrl(e.target.value); markDirty(); }}
                    disabled={busy}
                    autoComplete="off"
                  />
                </div>
              )}

              {/* Custom: optional API key */}
              {provider === "custom" && (
                <div className="form-field">
                  <label htmlFor="llm-custom-key">
                    API Key <span className="field-hint">(optional)</span>
                  </label>
                  {config?.has_api_key && config?.provider === "custom" && (
                    <div className="llm-key-status">
                      <span className="llm-chip llm-chip--key">API key configured</span>
                      <span className="llm-key-hint">Leave blank to keep existing. Enter a new key to replace it.</span>
                    </div>
                  )}
                  <input
                    id="llm-custom-key"
                    type="password"
                    placeholder="Leave blank if not required…"
                    value={apiKey}
                    onChange={(e) => { setApiKey(e.target.value); markDirty(); }}
                    disabled={busy}
                    autoComplete="new-password"
                  />
                </div>
              )}

              {/* Reason (optional) */}
              <div className="form-field">
                <label htmlFor="llm-reason">
                  Reason <span className="field-hint">(optional)</span>
                </label>
                <textarea
                  id="llm-reason"
                  className="llm-reason-input"
                  placeholder="Enter why you are making this configuration change…"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  maxLength={500}
                  rows={2}
                  disabled={busy}
                />
                {reason.length > 0 && (
                  <span className="llm-reason-counter">{reason.length}/500</span>
                )}
              </div>
            </div>

            {/* ── Verify + Save side-by-side ── */}
            <div className="llm-actions-row">
              {/* Verify cell */}
              <div className="llm-action-cell">
                <p className="llm-action-cell-title">Verify Connection</p>
                <p className="llm-action-cell-desc">
                  Test your configuration before saving.
                </p>
                {verifyError && <div className="llm-inline-error" role="alert">{verifyError}</div>}
                {verifyResult && (
                  <div className={`llm-verify-result llm-verify-result--${verifyResult.status}`} role="status">
                    {verifyResult.status === "verified" ? (
                      <>
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"/></svg>
                        Verified.
                        {verifyResult.model && <span className="llm-verify-model"> {verifyResult.model}</span>}
                      </>
                    ) : (
                      <>
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="12"/><line x1="12" y1="16" x2="12.01" y2="16"/></svg>
                        {friendlyVerifyMessage(verifyResult)}
                      </>
                    )}
                  </div>
                )}
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={handleVerify}
                  disabled={busy}
                >
                  {verifying
                    ? <><span className="spinner" style={{ width: 12, height: 12, marginRight: 6 }} />Verifying…</>
                    : "Verify Connection"}
                </button>
              </div>

              {/* Save cell */}
              <div className="llm-action-cell">
                <p className="llm-action-cell-title">Save Configuration</p>
                <p className="llm-action-cell-desc">
                  Saving will verify and activate the configuration.
                  {configured && " This replaces the existing configuration."}
                </p>
                {saveError && <div className="llm-inline-error" role="alert">{sanitiseErrorMessage(saveError)}</div>}
                {saveSuccess && <div className="llm-inline-success" role="status">{saveSuccess}</div>}
                <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={busy || verifyFailed}
                    aria-label="Save and activate LLM configuration"
                  >
                    {saving
                      ? <><span className="spinner" style={{ width: 12, height: 12, marginRight: 6, borderTopColor: "#fff" }} />Saving…</>
                      : configured ? "Update Configuration" : "Save & Activate"}
                  </button>
                  {!verifiedOk && !verifyFailed && !saving && (
                    <span className="llm-save-hint">Tip: verify first.</span>
                  )}
                  {verifyFailed && !saving && (
                    <span className="llm-save-hint" style={{ color: "var(--color-accent)" }}>
                      Verification failed — fix the issue and verify again before saving.
                    </span>
                  )}
                </div>
              </div>
            </div>
          </form>

          {/* ── Configuration History ── */}
          <div className="llm-section llm-section--history">
            <div className="llm-history-header">
              <h2 className="llm-section-title">Configuration History</h2>
              <button className="action-btn" onClick={loadHistory} disabled={historyLoading} aria-label="Refresh history">
                Refresh
              </button>
            </div>
            {historyLoading && <div className="state-loading"><span className="spinner" />Loading history…</div>}
            {!historyLoading && historyError && (
              <div className="state-error" role="alert">
                <strong>Could not load history.</strong>
                <p>{historyError}</p>
                <button className="retry-btn" onClick={loadHistory}>Retry</button>
              </div>
            )}
            {!historyLoading && !historyError && history.length === 0 && (
              <div className="table-empty"><p>No configuration history yet.</p></div>
            )}
            {!historyLoading && !historyError && history.length > 0 && (
              <div className="table-wrapper">
                <table className="data-table" aria-label="LLM configuration history">
                  <thead>
                    <tr>
                      <th>Date &amp; Time</th>
                      <th>Changed By</th>
                      <th>Change</th>
                      <th>Previous</th>
                      <th>New</th>
                      <th>Status</th>
                      <th>Reason</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map((h) => {
                      const prev = h.previous_config;
                      const next = h.new_config;
                      return (
                        <tr key={h.id}>
                          <td className="cell-id" style={{ whiteSpace: "nowrap" }}>{formatDateTime(h.created_at)}</td>
                          <td><span className="llm-role-pill">{h.changed_by_role ?? "—"}</span></td>
                          <td><span className="llm-change-type">{h.change_type ?? "—"}</span></td>
                          <td className="cell-description">
                            {prev ? <><strong>{providerLabel(prev.provider)}</strong> · {prev.model ?? "—"}</> : <span className="cell-empty">—</span>}
                          </td>
                          <td className="cell-description">
                            {next ? <><strong>{providerLabel(next.provider)}</strong> · {next.model ?? "—"}</> : <span className="cell-empty">—</span>}
                          </td>
                          <td><StatusChip status={h.verification_status} /></td>
                          <td className="cell-description">{h.reason ?? <span className="cell-empty">—</span>}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
