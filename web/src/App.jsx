import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const AXES = ["", "Estatal", "Federal", "Ciberseguridad"];
const ALL_COAHUILA_MUNICIPALITIES = [
  "ABASOLO", "ACUÑA", "ALLENDE", "ARTEAGA", "CANDELA", "CASTAÑOS",
  "CUATRO CIÉNEGAS", "ESCOBEDO", "FRANCISCO I. MADERO", "FRONTERA",
  "GENERAL CEPEDA", "GUERRERO", "HIDALGO", "JIMÉNEZ", "JUÁREZ",
  "LAMADRID", "MATAMOROS", "MONCLOVA", "MORELOS", "MÚZQUIZ",
  "NADADORES", "NAVA", "OCAMPO", "PARRAS", "PIEDRAS NEGRAS",
  "PROGRESO", "RAMOS ARIZPE", "SABINAS", "SACRAMENTO", "SALTILLO",
  "SAN BUENAVENTURA", "SAN JUAN DE SABINAS", "SAN PEDRO", "SIERRA MOJADA",
  "TORREÓN", "VIESCA", "VILLA UNIÓN", "ZARAGOZA",
];

const HOURS_LABELS = {
  2: "Últimas 2 horas",
  6: "Últimas 6 horas",
  24: "Últimas 24 horas",
  72: "Últimos 3 días",
  168: "Últimos 7 días",
  240: "Últimos 10 días",
};

const PLACE_TO_REGION = {
  SALTILLO: "Sureste", "RAMOS ARIZPE": "Sureste", ARTEAGA: "Sureste", PARRAS: "Sureste", "GENERAL CEPEDA": "Sureste",
  "TORREÓN": "Laguna", MATAMOROS: "Laguna", "SAN PEDRO": "Laguna", "FRANCISCO I. MADERO": "Laguna", VIESCA: "Laguna",
  MONCLOVA: "Centro", FRONTERA: "Centro", "CASTAÑOS": "Centro", "SAN BUENAVENTURA": "Centro", "CUATRO CIÉNEGAS": "Centro",
  NADADORES: "Centro", SACRAMENTO: "Centro", LAMADRID: "Centro", OCAMPO: "Centro", "SIERRA MOJADA": "Centro",
  ABASOLO: "Centro", ESCOBEDO: "Centro", CANDELA: "Centro",
  SABINAS: "Carbonífera", "SAN JUAN DE SABINAS": "Carbonífera", "MÚZQUIZ": "Carbonífera", "JUÁREZ": "Carbonífera", PROGRESO: "Carbonífera",
  "PIEDRAS NEGRAS": "Norte", "ACUÑA": "Norte", NAVA: "Norte", ALLENDE: "Norte", MORELOS: "Norte",
  ZARAGOZA: "Norte", "VILLA UNIÓN": "Norte", GUERRERO: "Norte", HIDALGO: "Norte", "JIMÉNEZ": "Norte",
  CIBERSEGURIDAD: "Ciberseguridad",
  NACIONAL: "Federal / Nacional",
};

const SCORE_LABELS = {
  45: "Medio+ (45+)",
  68: "Alto+ (68+)",
  85: "Crítico (85+)",
};

const SCOPE_LABELS = {
  colectivo_masivo: "Masivo / Colectivo (2+ personas)",
  Masivo: "Alcance Masivo",
  Colectivo: "Alcance Colectivo (3+)",
  "Múltiple": "Alcance Múltiple (2)",
  Individual: "Individual (1 persona)",
  Informativo: "Informativo / Opinión",
};

const SORT_LABELS = {
  recent: "Más recientes",
  impact: "Mayor relevancia",
  oldest: "Más antiguos",
  source: "Por página",
};

const BREAKDOWN_META = [
  { key: "alcance", label: "Alcance poblacional", max: 28, cls: "bf-alcance" },
  { key: "severidad", label: "Gravedad Tema Guardia", max: 36, cls: "bf-severidad" },
  { key: "urgencia", label: "Urgencia operativa", max: 16, cls: "bf-urgencia" },
  { key: "territorio", label: "Territorio Coahuila", max: 12, cls: "bf-territorio" },
  { key: "confirmacion", label: "Confirmación / Medios", max: 8, cls: "bf-confirmacion" },
];

const TIERS = [
  { key: "critico", label: "Crítico 85+", min: 85, max: 100, cls: "tier-crit" },
  { key: "alto", label: "Alto 68–84", min: 68, max: 84, cls: "tier-alto" },
  { key: "medio", label: "Medio 45–67", min: 45, max: 67, cls: "tier-medio" },
  { key: "bajo", label: "Bajo 22–44", min: 22, max: 44, cls: "tier-bajo" },
  { key: "minimo", label: "Mínimo <22", min: 0, max: 21, cls: "tier-minimo" },
];

function csvCell(val) {
  let raw = String(val ?? "");
  if (/^[=+\-@\t\r]/.test(raw.trimStart())) {
    raw = `'${raw}`;
  }
  return `"${raw.replace(/"/g, '""')}"`;
}

function getStoredAccessKey() {
  try {
    return sessionStorage.getItem("sipac_access_key") || "";
  } catch {
    return "";
  }
}

function setStoredAccessKey(key) {
  try {
    if (key) {
      sessionStorage.setItem("sipac_access_key", key);
    } else {
      sessionStorage.removeItem("sipac_access_key");
    }
  } catch {
    // ignore storage restrictions
  }
}

async function apiFetch(url, options = {}) {
  const key = getStoredAccessKey();
  const headers = new Headers(options.headers || {});
  if (key && !headers.has("X-Access-Key")) {
    headers.set("X-Access-Key", key);
  }
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401 && typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("sipac:auth-required"));
  }
  return res;
}

const DEFAULT_WA_CFG = {
  mode: "app", // "app" (default Windows Desktop) | "group" | "web"
  chatName: "CIBERNETICA SSP 2025",
  phone: "",
  groupUrl: "",
  label: "CIBERNETICA SSP 2025",
};

function loadWaConfig() {
  try {
    const raw = localStorage.getItem("sipac_wa_cfg_v2");
    if (!raw) return DEFAULT_WA_CFG;
    const parsed = JSON.parse(raw);
    const mode = ["app", "group", "web"].includes(parsed.mode) ? parsed.mode : "app";
    return {
      mode,
      chatName: String(parsed.chatName || "CIBERNETICA SSP 2025"),
      phone: String(parsed.phone || ""),
      groupUrl: String(parsed.groupUrl || ""),
      label: String(parsed.label || parsed.chatName || "CIBERNETICA SSP 2025"),
    };
  } catch {
    return DEFAULT_WA_CFG;
  }
}

function itemPngUrl(uid) {
  if (!uid) return "";
  return `/api/media/${encodeURIComponent(uid)}/png?v=3`;
}

async function writeTextUniversal(text) {
  if (navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // fall through to execCommand fallback for non-HTTPS LAN access
    }
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.left = "-9999px";
  document.body.appendChild(ta);
  ta.select();
  try {
    return document.execCommand("copy");
  } finally {
    ta.remove();
  }
}

async function fetchItemPngBlob(uid) {
  const res = await apiFetch(itemPngUrl(uid));
  if (res.ok) {
    const pngBlob = await res.blob();
    if (pngBlob && pngBlob.size > 64) {
      return pngBlob;
    }
  }
  const rawRes = await apiFetch(itemMediaUrl(uid));
  if (!rawRes.ok) throw new Error("No se pudo descargar la imagen");
  const blob = await rawRes.blob();
  if (blob.type === "image/png") return blob;

  const canvas = document.createElement("canvas");
  const objUrl = URL.createObjectURL(blob);
  try {
    const img = await new Promise((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = () => reject(new Error("Error decodificando imagen"));
      el.src = objUrl;
    });
    canvas.width = img.naturalWidth || 800;
    canvas.height = img.naturalHeight || 450;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0);
    const pngBlob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!pngBlob) throw new Error("No se pudo convertir imagen a PNG");
    return pngBlob;
  } finally {
    URL.revokeObjectURL(objUrl);
  }
}

function buildWhatsAppSendUrl(payloadText, cfg) {
  const mode = cfg?.mode || "app";
  const digits = String(cfg?.phone || "").replace(/\D/g, "");
  const groupUrl = String(cfg?.groupUrl || "").trim();
  const groupMatch = groupUrl.match(/chat\.whatsapp\.com\/([A-Za-z0-9_-]{10,40})/i);

  if (mode !== "web" && groupMatch) {
    return `whatsapp://chat?code=${groupMatch[1]}`;
  }
  if (
    mode === "group" &&
    (groupUrl.startsWith("https://chat.whatsapp.com/") ||
      groupUrl.startsWith("https://web.whatsapp.com/"))
  ) {
    return groupUrl;
  }
  const q = new URLSearchParams();
  if (digits) q.set("phone", digits);
  q.set("text", payloadText);
  if (mode === "web") {
    return `https://web.whatsapp.com/send?${q.toString()}`;
  }
  return digits ? `whatsapp://send?${q.toString()}` : "whatsapp://";
}

function triggerWhatsAppUrl(url, mode) {
  if (mode !== "web" || url.startsWith("whatsapp://")) {
    const a = document.createElement("a");
    a.href = url;
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    a.remove();
    return;
  }
  window.open(url, "sipac_wa_novedad");
}

function itemMediaUrl(uid) {
  if (!uid) return "";
  return `/api/media/${encodeURIComponent(uid)}?v=2`;
}

function proxyFallbackUrl(rawUrl) {
  if (!rawUrl) return "";
  return `/api/image-proxy?url=${encodeURIComponent(rawUrl)}`;
}

function safeExternalUrl(raw) {
  if (!raw) return "#";
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "http:" || parsed.protocol === "https:" ? raw : "#";
  } catch {
    return "#";
  }
}

function stripEmojis(text) {
  return (text || "")
    .replace(/[\p{Extended_Pictographic}\p{Emoji_Presentation}\uFE0F\u200D\u200B]/gu, " ")
    .replace(/\s+/g, " ")
    .replace(/^[\s•·\-–—:|]+/, "")
    .trim();
}

function cleanDisplayTitle(raw) {
  let s = stripEmojis(raw || "");
  s = s.replace(/^(?:\*[^*]{2,28}\*\s*|#[A-Za-zÁÉÍÓÚÑáéíóúñ0-9_]+\s*\|\s*|\|+\s*)+/g, "");
  s = s.replace(/(?:\s+#[A-Za-zÁÉÍÓÚÑáéíóúñ0-9_]+){2,}$/g, "");
  s = s.replace(/\*+/g, "").replace(/\s{2,}/g, " ").trim();
  return s || stripEmojis(raw || "");
}

function cleanOpeningText(item) {
  const cleanTitle = stripEmojis(item.title || "");
  const cleanSummary = stripEmojis(item.summary || "");
  const base = cleanTitle || cleanSummary;
  const cleaned = base.replace(/^[#¡!]+/, "").trim();
  const firstSentence = cleaned.split(/(?<=[.!?])\s+/)[0] || cleaned;
  return firstSentence.replace(/\.{3,}$/, "").replace(/…$/, "").trim();
}

function extraSummary(cleanTitle, cleanSummary) {
  if (!cleanSummary) return "";
  const t = cleanTitle.toLowerCase();
  const s = cleanSummary.toLowerCase();
  if (s === t) return "";
  if (s.startsWith(t.slice(0, 40))) {
    const rest = cleanSummary.slice(cleanTitle.length).replace(/^[\s.,:;—\-–…]+/, "").trim();
    return rest.length >= 20 ? rest : "";
  }
  return cleanSummary;
}

function priorityInfo(score) {
  if (score >= 85) {
    return {
      label: "CRÍTICO",
      tone: "prio-crit",
      cls: "prio-badge prio-crit",
      cardCls: "card--crit",
      rowCls: "row--crit",
    };
  }
  if (score >= 68) {
    return {
      label: "ALTO",
      tone: "prio-high",
      cls: "prio-badge prio-high",
      cardCls: "card--high",
      rowCls: "row--high",
    };
  }
  if (score >= 45) {
    return {
      label: "MEDIO",
      tone: "prio-med",
      cls: "prio-badge prio-med",
      cardCls: "card--med",
      rowCls: "row--med",
    };
  }
  if (score >= 22) {
    return {
      label: "BAJO",
      tone: "prio-low",
      cls: "prio-badge prio-low",
      cardCls: "",
      rowCls: "",
    };
  }
  return {
    label: "MÍNIMO",
    tone: "prio-min",
    cls: "prio-badge prio-min",
    cardCls: "",
    rowCls: "",
  };
}

function scopeTagClass(scopeName) {
  if (scopeName === "Masivo") return "tag tag--clickable tag-scope tag-scope--masivo";
  if (scopeName === "Colectivo") return "tag tag--clickable tag-scope tag-scope--colectivo";
  if (scopeName === "Múltiple") return "tag tag--clickable tag-scope tag-scope--multiple";
  if (scopeName === "Individual") return "tag tag--clickable tag-scope tag-scope--individual";
  return "tag tag--clickable tag-scope tag-scope--info";
}

function axisTagClass(axisName) {
  if (axisName === "Federal") return "tag tag--clickable tag-axis tag-axis--federal";
  if (axisName === "Ciberseguridad") return "tag tag--clickable tag-axis tag-axis--ciber";
  return "tag tag--clickable tag-axis";
}

function formatDate(raw) {
  if (!raw) return "Sin fecha";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw;
  return d.toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" });
}

function formatRelative(raw) {
  if (!raw) return "Reciente";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return "Reciente";
  const diffMin = Math.max(0, Math.round((Date.now() - d.getTime()) / 60000));
  if (diffMin < 2) return "Hace un momento";
  if (diffMin < 60) return `Hace ${diffMin} min`;
  const diffH = Math.round(diffMin / 60);
  if (diffH < 24) return `Hace ${diffH} h`;
  const diffD = Math.round(diffH / 24);
  return diffD === 1 ? "Hace 1 día" : `Hace ${diffD} días`;
}

function formatClockParts(nowMs) {
  const d = new Date(nowMs);
  const dias = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
  const meses = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"];
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const ss = String(d.getSeconds()).padStart(2, "0");
  return {
    hora: `${hh}:${mm}:${ss}`,
    fecha: `${dias[d.getDay()]}, ${d.getDate()} ${meses[d.getMonth()]}`,
  };
}

export default function App() {
  const [view, setView] = useState("monitor"); // "monitor" | "facebook"
  const [tema, setTema] = useState(
    () => document.documentElement.getAttribute("data-tema") || "oscuro"
  );
  const [stats, setStats] = useState({
    total: 0,
    with_image: 0,
    critical_count: 0,
    high_impact: 0,
    collective_count: 0,
    dispatched_count: 0,
    reviewed_count: 0,
    tier_counts: { critico: 0, alto: 0, medio: 0, bajo: 0, minimo: 0 },
    avg_score: 0,
    media_cache_keep_days: 10,
    media_cache_files: 0,
    rsshub: { ok: true, url: "http://localhost:1200" },
    by_source: [],
    active_sources: [],
    by_axis: [],
    by_place: [],
    by_region: [],
    municipalities: ALL_COAHUILA_MUNICIPALITIES,
    top_topics: [],
    ai: {
      ok: false,
      configured: false,
      provider: "gemini",
      model: "gemini-3.5-flash-lite",
      provider_statuses: [],
      evaluated_count: 0,
      last_error: "",
    },
  });
  const [items, setItems] = useState([]);
  const [fbData, setFbData] = useState({ page_id: "", posts: [], error: null });

  const [axis, setAxis] = useState("");
  const [place, setPlace] = useState("");
  const [region, setRegion] = useState("");
  const [source, setSource] = useState("");
  const [sourceQuery, setSourceQuery] = useState("");
  const [sourceChannel, setSourceChannel] = useState("all");
  const [scope, setScope] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [hours, setHours] = useState(0);
  const [onlyMatched, setOnlyMatched] = useState(false);
  const [hideNoise, setHideNoise] = useState(false);
  const [groupEvents, setGroupEvents] = useState(true);
  const [layoutMode, setLayoutMode] = useState(() => {
    try {
      const saved = localStorage.getItem("sipac_layout_mode");
      return saved === "table" ? "table" : "cards";
    } catch {
      return "cards";
    }
  });
  const [searchInput, setSearchInput] = useState("");
  const [q, setQ] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [maxScore, setMaxScore] = useState(100);
  const [sort, setSort] = useState("recent_relevant");

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  const [quickCopiedId, setQuickCopiedId] = useState(null);
  const [expandedClusters, setExpandedClusters] = useState({});
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);
  const hasLoadedRef = useRef(false);
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const searchInputRef = useRef(null);

  // Modals: WhatsApp Ficha, Expediente Multicriterio & Corte de Guardia
  const [fichaItem, setFichaItem] = useState(null);
  const [fichaText, setFichaText] = useState("");
  const [fichaStatus, setFichaStatus] = useState("");
  const fichaImgRef = useRef(null);
  const [detailItem, setDetailItem] = useState(null);
  const [briefingOpen, setBriefingOpen] = useState(false);
  const [briefingText, setBriefingText] = useState("");
  const [briefingStatus, setBriefingStatus] = useState("");
  const [waConfig, setWaConfig] = useState(() => loadWaConfig());
  const [waConfigOpen, setWaConfigOpen] = useState(false);
  const [lanModalOpen, setLanModalOpen] = useState(false);
  const [selectedLanUrl, setSelectedLanUrl] = useState("");
  const [secModalOpen, setSecModalOpen] = useState(false);
  const [secStatus, setSecStatus] = useState(null);
  const [secLoading, setSecLoading] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authKeyInput, setAuthKeyInput] = useState("");
  const [authError, setAuthError] = useState("");
  const [waToast, setWaToast] = useState(null);
  const waToastTimerRef = useRef(null);

  const changeLayoutMode = useCallback((nextMode) => {
    setLayoutMode(nextMode);
    try {
      localStorage.setItem("sipac_layout_mode", nextMode);
    } catch {
      // ignore storage errors
    }
  }, []);

  const toggleTema = useCallback(() => {
    setTema((prev) => {
      const next = prev === "oscuro" ? "claro" : "oscuro";
      document.documentElement.setAttribute("data-tema", next);
      localStorage.setItem("sipac_modo", next);
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) {
        meta.setAttribute("content", next === "claro" ? "#0b1d33" : "#111317");
      }
      return next;
    });
  }, []);

  // Debounce searchInput -> q for smooth, responsive typing
  useEffect(() => {
    const trimmed = searchInput.trim();
    if (!trimmed) {
      setQ("");
      return;
    }
    const timer = setTimeout(() => {
      setQ(trimmed);
    }, 220);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const loadData = useCallback(async (silent = false) => {
    const seq = ++requestSeqRef.current;
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    if (!silent) {
      if (!hasLoadedRef.current) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
    }
    setError(null);
    try {
      const params = new URLSearchParams({
        limit: "220",
        min_score: String(minScore),
        max_score: String(maxScore),
        has_image: "true",
        sort,
      });
      if (axis) params.set("axis", axis);
      if (place) params.set("place", place);
      else if (region) params.set("region", region);
      if (source) params.set("source", source);
      if (scope) params.set("scope", scope);
      if (statusFilter) params.set("status", statusFilter);
      if (hours > 0) params.set("hours", String(hours));
      if (onlyMatched) params.set("only_matched", "true");
      if (hideNoise) params.set("hide_noise", "true");
      if (q.trim()) params.set("q", q.trim());

      const [statsRes, itemsRes, fbRes] = await Promise.all([
        apiFetch("/api/stats", { signal: controller.signal }),
        apiFetch(`/api/items?${params.toString()}`, { signal: controller.signal }),
        apiFetch("/api/facebook/posts", { signal: controller.signal }),
      ]);

      if (statsRes.status === 401 || itemsRes.status === 401) {
        setAuthModalOpen(true);
        throw new Error("Acceso protegido con clave de seguridad");
      }
      if (!statsRes.ok || !itemsRes.ok || !fbRes.ok) {
        throw new Error("No se pudo conectar con la API local");
      }

      const [statsJson, itemsJson, fbJson] = await Promise.all([
        statsRes.json(),
        itemsRes.json(),
        fbRes.json(),
      ]);
      if (seq !== requestSeqRef.current) return;

      hasLoadedRef.current = true;
      setStats(statsJson);
      if (statsJson.wa_config && !localStorage.getItem("sipac_wa_cfg_v2")) {
        setWaConfig(statsJson.wa_config);
      }
      if (!selectedLanUrl && statsJson.lan_urls?.length > 0) {
        setSelectedLanUrl(statsJson.lan_urls[0]);
      }
      setItems(itemsJson.items || []);
      setFbData({
        page_id: fbJson.page_id || "",
        posts: fbJson.posts || [],
        error: fbJson.error || null,
      });
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (seq !== requestSeqRef.current) return;
      setError(err.message || "Error cargando datos");
    } finally {
      if (seq === requestSeqRef.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [axis, hideNoise, hours, maxScore, minScore, onlyMatched, place, q, region, scope, sort, source, statusFilter]);

  useEffect(() => {
    loadData(false);
    const id = setInterval(() => loadData(true), 60000);
    return () => {
      clearInterval(id);
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [loadData]);

  useEffect(() => {
    const onAuthRequired = () => setAuthModalOpen(true);
    window.addEventListener("sipac:auth-required", onAuthRequired);
    return () => window.removeEventListener("sipac:auth-required", onAuthRequired);
  }, []);

  useEffect(() => {
    const tick = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);

  const openSecurityModal = useCallback(async () => {
    setSecModalOpen(true);
    setSecLoading(true);
    try {
      const res = await apiFetch("/api/security/status");
      if (res.ok) {
        const data = await res.json();
        setSecStatus(data);
      }
    } catch {
      // ignore offline error
    } finally {
      setSecLoading(false);
    }
  }, []);

  const buildWhatsAppLine = useCallback((item) => {
    const loc = item.place || "COAHUILA";
    const opening = item.wa_brief ? stripEmojis(item.wa_brief) : cleanOpeningText(item);
    return `${loc}: ${opening}`;
  }, []);

  const visibleItems = useMemo(() => {
    if (!groupEvents || items.length === 0) return items;
    const byCluster = new Map();
    const order = [];
    for (const it of items) {
      const cid = it.cluster_id || it.uid;
      if (!byCluster.has(cid)) {
        byCluster.set(cid, []);
        order.push(cid);
      }
      byCluster.get(cid).push(it);
    }
    return order.map((cid) => {
      const group = byCluster.get(cid);
      if (group.length === 1) return group[0];
      const sortedGroup = [...group].sort((a, b) => (b.score || 0) - (a.score || 0));
      const primary = sortedGroup[0];
      const siblingsInView = sortedGroup.slice(1).map((s) => ({
        uid: s.uid,
        source: s.source,
        url: s.url,
        score: s.score,
        published_at: s.published_at || s.published || s.created_at,
      }));
      return {
        ...primary,
        _collapsed_siblings: siblingsInView,
      };
    });
  }, [groupEvents, items]);

  const openBriefing = useCallback(() => {
    const d = new Date();
    const fecha = d.toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" });
    const srcList = visibleItems;
    const crit = srcList.filter((it) => it.score >= 85);
    const high = srcList.filter((it) => it.score >= 68 && it.score < 85).slice(0, 8);
    const collective = srcList.filter(
      (it) => it.score < 68 && (it.scope === "Masivo" || it.scope === "Colectivo")
    ).slice(0, 4);

    const lines = [
      `CORTE EJECUTIVO DE GUARDIA — SIPAC COAHUILA`,
      `Fecha/Hora: ${fecha} | Notas analizadas: ${srcList.length} | Fuentes RSSHub: ${(stats.active_sources || []).length}`,
      `Resumen niveles: Critico ${stats.tier_counts?.critico || crit.length} | Alto ${stats.tier_counts?.alto || 0} | Colectivo/Masivo ${stats.collective_count || 0}`,
      "",
    ];
    if (crit.length > 0) {
      lines.push(`ALERTAS CRITICAS (85+):`);
      crit.forEach((it, idx) => {
        lines.push(`${idx + 1}. [${it.score} · ${it.scope || it.axis}] ${buildWhatsAppLine(it)}`);
        lines.push(`   ${it.url}`);
      });
      lines.push("");
    }
    if (high.length > 0) {
      lines.push(`ALTO IMPACTO Y SEGUIMIENTO (68-84):`);
      high.forEach((it, idx) => {
        lines.push(`${idx + 1}. [${it.score} · ${it.scope || it.axis}] ${buildWhatsAppLine(it)}`);
        lines.push(`   ${it.url}`);
      });
      lines.push("");
    }
    if (collective.length > 0) {
      lines.push(`AFECTACION COLECTIVA / MASIVA:`);
      collective.forEach((it, idx) => {
        lines.push(`${idx + 1}. [${it.score} · ${it.scope}] ${buildWhatsAppLine(it)}`);
        lines.push(`   ${it.url}`);
      });
    }
    setBriefingText(lines.join("\n").trim());
    setBriefingStatus("");
    setBriefingOpen(true);
  }, [buildWhatsAppLine, stats, visibleItems]);

  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = (e.target && e.target.tagName) || "";
      const isEditing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setView("monitor");
        searchInputRef.current?.focus();
      } else if (!isEditing && e.key === "/") {
        e.preventDefault();
        setView("monitor");
        searchInputRef.current?.focus();
      } else if (e.altKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        toggleTema();
      } else if (e.altKey && e.key.toLowerCase() === "r") {
        e.preventDefault();
        openBriefing();
      } else if (e.altKey && e.key.toLowerCase() === "g") {
        e.preventDefault();
        setGroupEvents((prev) => !prev);
      } else if (e.altKey && e.key.toLowerCase() === "v") {
        e.preventDefault();
        changeLayoutMode(layoutMode === "cards" ? "table" : "cards");
      } else if (e.key === "Escape") {
        if (authModalOpen) setAuthModalOpen(false);
        else if (secModalOpen) setSecModalOpen(false);
        else if (lanModalOpen) setLanModalOpen(false);
        else if (waConfigOpen) setWaConfigOpen(false);
        else if (fichaItem) setFichaItem(null);
        else if (detailItem) setDetailItem(null);
        else if (briefingOpen) setBriefingOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [authModalOpen, briefingOpen, changeLayoutMode, detailItem, fichaItem, lanModalOpen, layoutMode, openBriefing, secModalOpen, toggleTema, waConfigOpen]);

  async function handleScan() {
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch("/api/scan?include_seen=true&only_with_image=true", {
        method: "POST",
      });
      if (res.status === 429) {
        throw new Error("Demasiadas solicitudes de análisis; espera un minuto.");
      }
      if (!res.ok) throw new Error("Error ejecutando análisis de fuentes");
      const data = await res.json();
      if (data.skipped) {
        setNotice("Ya hay un análisis en curso; espera unos segundos.");
      } else {
        const purgedMsg = data.media_pruned
          ? ` · ${data.media_pruned} imágenes expiradas purgadas`
          : "";
        setNotice(
          `Análisis completado: ${data.collected} publicaciones revisadas, ${data.saved} guardadas con evidencia gráfica${purgedMsg}.`
        );
      }
      await loadData(false);
    } catch (err) {
      setError(err.message || "Falló el análisis de fuentes");
    } finally {
      setScanning(false);
    }
  }

  async function markItemStatus(uid, nextStatus) {
    if (!uid) return;
    let prevStatus = "detected";
    setItems((prev) =>
      prev.map((it) => {
        if (it.uid === uid) {
          prevStatus = it.status || "detected";
          return { ...it, status: nextStatus };
        }
        return it;
      })
    );
    setDetailItem((prev) => (prev && prev.uid === uid ? { ...prev, status: nextStatus } : prev));
    setFichaItem((prev) => (prev && prev.uid === uid ? { ...prev, status: nextStatus } : prev));
    if (prevStatus !== nextStatus) {
      setStats((prev) => {
        const deltaDisp =
          (nextStatus === "dispatched" ? 1 : 0) - (prevStatus === "dispatched" ? 1 : 0);
        return {
          ...prev,
          dispatched_count: Math.max(0, (prev.dispatched_count || 0) + deltaDisp),
        };
      });
    }
    try {
      await apiFetch(`/api/items/${encodeURIComponent(uid)}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
    } catch {
      // ignore offline toggle error
    }
  }

  function showWaHelperToast(info) {
    if (waToastTimerRef.current) {
      clearTimeout(waToastTimerRef.current);
    }
    setWaToast(info);
    waToastTimerRef.current = setTimeout(() => {
      setWaToast(null);
    }, 14000);
  }

  function updateWaConfigField(patch) {
    setWaConfig((prev) => {
      const next = { ...prev, ...patch };
      if (patch.chatName !== undefined && patch.label === undefined) {
        next.label = patch.chatName;
      }
      try {
        localStorage.setItem("sipac_wa_cfg_v2", JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  }

  async function saveWaConfigRemote() {
    try {
      localStorage.setItem("sipac_wa_cfg_v2", JSON.stringify(waConfig));
    } catch {
      // ignore storage errors
    }
    try {
      const res = await apiFetch("/api/wa-config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(waConfig),
      });
      if (res.status === 403) {
        setWaConfigOpen(false);
        setNotice("Configuración protegida: solo modificable desde el equipo principal o con clave de acceso.");
        return;
      }
      if (res.ok) {
        const saved = await res.json();
        setWaConfig(saved);
        localStorage.setItem("sipac_wa_cfg_v2", JSON.stringify(saved));
      }
    } catch {
      // keep local config if API offline
    }
    setWaConfigOpen(false);
    setNotice(`Destino WhatsApp guardado: ${waConfig.chatName || waConfig.label} (${waConfig.mode === "web" ? "Web" : "App Windows"})`);
  }

  function openFicha(item) {
    setFichaItem(item);
    setFichaText(buildWhatsAppLine(item));
    setFichaStatus("");
  }

  async function copyImageForWhatsApp(item, customText = "") {
    const cleanText = stripEmojis(customText || buildWhatsAppLine(item));
    const payload = `${cleanText}\n${item.url}`;

    let browserOk = false;
    const canRich =
      typeof navigator.clipboard?.write === "function" &&
      typeof window.ClipboardItem === "function";

    // Write ONLY pure image/png in ClipboardItem so WhatsApp pastes the actual photo (never overridden by text/plain)
    const browserPromise = canRich
      ? navigator.clipboard
          .write([new window.ClipboardItem({ "image/png": fetchItemPngBlob(item.uid) })])
          .then(() => {
            browserOk = true;
            return true;
          })
          .catch(() => false)
      : Promise.resolve(false);

    // Also mirror directly onto the host Windows OS clipboard (works over LAN HTTP too)
    const hostPromise = apiFetch(`/api/host-clipboard/${encodeURIComponent(item.uid)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: payload }),
      keepalive: true,
    })
      .then((r) => (r.ok ? r.json() : { ok: false }))
      .catch(() => ({ ok: false }));

    const [bRes, hRes] = await Promise.all([browserPromise, hostPromise]);
    const imageCopied = Boolean(bRes || browserOk || hRes?.ok);

    if (!imageCopied) {
      // Remote non-HTTPS LAN client fallback: download image file + copy text
      const dl = document.createElement("a");
      dl.href = itemPngUrl(item.uid);
      dl.download = `novedad-${(item.place || "coahuila").toLowerCase()}.png`;
      document.body.appendChild(dl);
      dl.click();
      dl.remove();
      await writeTextUniversal(payload);
    }

    setQuickCopiedId(`foto_${item.uid}`);
    markItemStatus(item.uid, "dispatched");
    showWaHelperToast({
      item,
      payload,
      mode: imageCopied ? "copied" : "downloaded",
      msg: imageCopied
        ? "Foto copiada al portapapeles (pega en WhatsApp con Ctrl+V). Pulsa '2. Copiar Texto' para pegar el reporte."
        : "Foto descargada y texto copiado (este equipo remoto está en red HTTP).",
    });
    setTimeout(() => {
      setQuickCopiedId((prev) => (prev === `foto_${item.uid}` ? null : prev));
    }, 2200);
    return imageCopied;
  }

  async function copyTextForWhatsApp(item, customText = "") {
    const cleanText = stripEmojis(customText || buildWhatsAppLine(item));
    const payload = `${cleanText}\n${item.url}`;
    const ok = await writeTextUniversal(payload);
    if (!ok) {
      setError("No se pudo copiar texto al portapapeles");
      return false;
    }
    setQuickCopiedId(`txt_${item.uid}`);
    markItemStatus(item.uid, "dispatched");
    showWaHelperToast({
      item,
      payload,
      mode: "text_only",
      msg: "Texto y enlace copiados al portapapeles (listo para Ctrl+V).",
    });
    setTimeout(() => {
      setQuickCopiedId((prev) => (prev === `txt_${item.uid}` ? null : prev));
    }, 2200);
    return true;
  }

  async function sendToWhatsAppWithImage(item, customText = "") {
    const cleanText = stripEmojis(customText || buildWhatsAppLine(item));
    const payload = `${cleanText}\n${item.url}`;
    const chatLabel = waConfig.chatName || waConfig.label || "CIBERNETICA SSP 2025";

    if (waConfig.mode !== "web") {
      // Default: open native Windows WhatsApp Desktop app directly with pure bitmap on Ctrl+V + text in Win+V
      let hostRes = { ok: false, host: false, direct_group: false };
      try {
        const r = await apiFetch(`/api/host-whatsapp/open/${encodeURIComponent(item.uid)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: payload,
            chat_name: chatLabel,
            phone: waConfig.phone || "",
            group_url: waConfig.groupUrl || "",
          }),
        });
        if (r.ok) {
          hostRes = await r.json();
        }
      } catch {
        // ignore and handle via client fallback below
      }

      if (hostRes.host && hostRes.ok) {
        markItemStatus(item.uid, "dispatched");
        setQuickCopiedId(`foto_${item.uid}`);
        showWaHelperToast({
          item,
          payload,
          mode: "sent",
          msg: hostRes.direct_group
            ? `App Windows abierta en "${chatLabel}" con foto en Ctrl+V. Pega la imagen y luego usa '2. Copiar Texto'.`
            : `WhatsApp Windows abierto · Entra a "${chatLabel}", pega la foto con Ctrl+V y luego pulsa '2. Copiar Texto' (o Win+V).`,
        });
        setTimeout(() => {
          setQuickCopiedId((prev) => (prev === `foto_${item.uid}` ? null : prev));
        }, 2200);
        return;
      }

      // Remote LAN device or non-Windows browser: copy pure image first, then launch local whatsapp:// app
      const hasImg = await copyImageForWhatsApp(item, customText);
      const nativeUrl = buildWhatsAppSendUrl(payload, waConfig);
      triggerWhatsAppUrl(nativeUrl, "app");
      markItemStatus(item.uid, "dispatched");
      showWaHelperToast({
        item,
        payload,
        mode: hasImg ? "sent" : "sent_text",
        msg: `App WhatsApp abierta hacia "${chatLabel}". ${
          hasImg ? "Foto lista en portapapeles (pega primero y luego '2. Copiar Texto')." : "Adjunta la foto descargada y pega el texto."
        }`,
      });
      return;
    }

    // Explicit optional "web" mode: copy pure photo BEFORE opening WhatsApp Web tab
    const hasImg = await copyImageForWhatsApp(item, customText);
    const webUrl = buildWhatsAppSendUrl(payload, { ...waConfig, mode: "web" });
    triggerWhatsAppUrl(webUrl, "web");
    markItemStatus(item.uid, "dispatched");
    showWaHelperToast({
      item,
      payload,
      mode: hasImg ? "sent" : "sent_text",
      msg: `WhatsApp Web abierto hacia "${chatLabel}" con texto precargado; pulsa Ctrl+V para adjuntar la fotografía.`,
    });
  }

  async function copyOnlyText(payload) {
    const ok = await writeTextUniversal(payload);
    if (ok) {
      setWaToast((prev) =>
        prev ? { ...prev, msg: "Texto y enlace copiados. Pega con Ctrl+V en WhatsApp." } : prev
      );
    } else {
      setError("No se pudo copiar solo texto");
    }
  }

  async function shareNativeWithImage(item, customText = "") {
    if (typeof navigator.share !== "function") return;
    const cleanText = stripEmojis(customText || buildWhatsAppLine(item));
    const payload = `${cleanText}\n${item.url}`;
    try {
      const blob = await fetchItemPngBlob(item.uid);
      const file = new File([blob], `novedad-${(item.place || "coahuila").toLowerCase()}.png`, {
        type: "image/png",
      });
      if (navigator.canShare && navigator.canShare({ files: [file] })) {
        await navigator.share({ files: [file], text: payload, title: cleanText });
      } else {
        await navigator.share({ text: payload, url: item.url });
      }
      markItemStatus(item.uid, "dispatched");
      setFichaStatus("Imagen y texto compartidos a WhatsApp.");
    } catch (err) {
      if (err && err.name !== "AbortError") {
        setFichaStatus("Compartir directo bloqueado; usando Foto en portapapeles + Chat.");
        await sendToWhatsAppWithImage(item, customText);
      }
    }
  }

  async function copyFichaImage() {
    if (!fichaItem) return;
    setFichaStatus("Copiando fotografía al portapapeles...");
    const ok = await copyImageForWhatsApp(fichaItem, fichaText);
    setFichaStatus(
      ok
        ? "Fotografía copiada (Ctrl+V en WhatsApp). Pulsa 'Copiar solo texto' si aún falta el texto."
        : "Foto descargada y texto copiado al portapapeles."
    );
  }

  async function copyFichaTextAndLink() {
    if (!fichaItem) return;
    const ok = await copyTextForWhatsApp(fichaItem, fichaText);
    setFichaStatus(ok ? "Texto y enlace copiados · Marcada como Enviada WA" : "Error al copiar texto");
  }

  function exportCsv() {
    const headers = [
      "Score",
      "Nivel",
      "Alcance",
      "Eje",
      "Region",
      "Municipio",
      "Estado",
      "Fuente",
      "Titulo",
      "Resumen",
      "Criterios",
      "Razon_IA",
      "Fecha",
      "URL",
    ];
    const rows = visibleItems.map((it) => [
      it.score,
      priorityInfo(it.score).label,
      it.scope || "",
      it.axis || "",
      PLACE_TO_REGION[it.place] || (it.place === "COAHUILA" ? "Estatal" : ""),
      it.place || "COAHUILA",
      it.status || "detected",
      it.source || "",
      stripEmojis(it.title || ""),
      stripEmojis(it.summary || ""),
      (it.criteria || []).join(" | "),
      it.ai_reason || "",
      it.published_at || it.published || it.created_at || "",
      it.url || "",
    ]);
    const csvBody = [headers, ...rows].map((r) => r.map(csvCell).join(",")).join("\r\n");
    const blob = new Blob([`\uFEFF${csvBody}`], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
    a.href = url;
    a.download = `SIPAC_Coahuila_${stamp}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    setNotice(`Exportadas ${visibleItems.length} notas a CSV para análisis.`);
  }

  function selectTier(tier) {
    if (minScore === tier.min && maxScore === tier.max) {
      setMinScore(0);
      setMaxScore(100);
    } else {
      setMinScore(tier.min);
      setMaxScore(tier.max);
      if (tier.min < 22) setHideNoise(false);
    }
  }

  function clearAllFilters() {
    setAxis("");
    setPlace("");
    setRegion("");
    setSource("");
    setSourceQuery("");
    setSourceChannel("all");
    setScope("");
    setStatusFilter("");
    setHours(0);
    setOnlyMatched(false);
    setHideNoise(false);
    setSearchInput("");
    setQ("");
    setMinScore(0);
    setMaxScore(100);
    setSort("recent_relevant");
  }

  function applyTopicQuery(topic) {
    setView("monitor");
    const same = searchInput.trim().toLowerCase() === topic.toLowerCase();
    const nextVal = same ? "" : topic;
    setSearchInput(nextVal);
    setQ(nextVal);
  }

  const municipalities =
    stats.municipalities && stats.municipalities.length > 0
      ? stats.municipalities
      : ALL_COAHUILA_MUNICIPALITIES;

  const axisCountMap = Object.fromEntries(
    (stats.by_axis || []).map((a) => [a.axis, a.count])
  );
  const placeCountMap = Object.fromEntries(
    (stats.by_place || []).map((p) => [p.place, p.count])
  );
  const clock = formatClockParts(nowMs);
  const keepDays = stats.media_cache_keep_days || 10;
  const cacheFiles = stats.media_cache_files ?? stats.with_image;

  const activeChips = [];
  if (axis) {
    activeChips.push({
      key: "axis",
      label: `Eje: ${axis}`,
      onClear: () => setAxis(""),
    });
  }
  if (place) {
    activeChips.push({
      key: "place",
      label: `Municipio: ${place}`,
      onClear: () => setPlace(""),
    });
  }
  if (region && !place) {
    activeChips.push({
      key: "region",
      label: `Región: ${region}`,
      onClear: () => setRegion(""),
    });
  }
  if (source) {
    activeChips.push({
      key: "source",
      label: `Página: ${source.replace(/^(?:Facebook|Web RSS)\s*—\s*/i, "")}`,
      onClear: () => setSource(""),
    });
  }
  if (scope) {
    activeChips.push({
      key: "scope",
      label: SCOPE_LABELS[scope] || `Alcance: ${scope}`,
      onClear: () => setScope(""),
    });
  }
  if (statusFilter) {
    const stLabels = {
      pending: "Pendientes de envío",
      dispatched: "Enviadas WA",
      reviewed: "Revisadas",
    };
    activeChips.push({
      key: "statusFilter",
      label: stLabels[statusFilter] || statusFilter,
      onClear: () => setStatusFilter(""),
    });
  }
  if (hours > 0) {
    activeChips.push({
      key: "hours",
      label: HOURS_LABELS[hours] || `Últimas ${hours}h`,
      onClear: () => setHours(0),
    });
  }
  if (minScore > 0 || maxScore < 100) {
    const matchedTier = TIERS.find((t) => t.min === minScore && t.max === maxScore);
    activeChips.push({
      key: "minScore",
      label: matchedTier
        ? `Nivel: ${matchedTier.label}`
        : maxScore < 100
        ? `Score ${minScore}–${maxScore}`
        : SCORE_LABELS[minScore] || `Impacto ${minScore}+`,
      onClear: () => {
        setMinScore(0);
        setMaxScore(100);
      },
    });
  }
  if (hideNoise) {
    activeChips.push({
      key: "hideNoise",
      label: "Sin ruido (<22)",
      onClear: () => setHideNoise(false),
    });
  }
  if (onlyMatched) {
    activeChips.push({
      key: "onlyMatched",
      label: "Solo alertas",
      onClear: () => setOnlyMatched(false),
    });
  }
  if (q) {
    activeChips.push({
      key: "q",
      label: `Búsqueda: "${q}"`,
      onClear: () => {
        setSearchInput("");
        setQ("");
      },
    });
  }
  if (sort !== "recent_relevant") {
    activeChips.push({
      key: "sort",
      label: `Orden: ${SORT_LABELS[sort] || sort}`,
      onClear: () => setSort("recent_relevant"),
    });
  }

  return (
    <>
      <header className="app-header">
        <div className="app-header__top">
          <div className="app-header__contenedor">
            <div
              className="app-brand"
              title="SIPAC Coahuila — Sistema de Inteligencia y Patrullaje Cibernético | Policía Cibernética y Estatal"
            >
              <div className="app-brand__logos">
                <div
                  className="app-brand__banner-wrapper"
                  title="Gobierno del Estado de Coahuila · Secretaría de Seguridad Pública"
                >
                  <img
                    src="/img/principal.png"
                    alt="Gobierno de Coahuila · SSP"
                    className="app-brand__banner-img"
                  />
                </div>
                <span className="app-brand__divisor" aria-hidden="true" />
                <div className="app-brand__emblemas-grupo">
                  <div className="app-brand__emblema-badge" title="Orden y Seguridad Coahuila">
                    <img
                      src="/img/OYSC.png"
                      alt="Orden y Seguridad Coahuila"
                      className="app-brand__logo-circulo"
                    />
                  </div>
                  <div className="app-brand__emblema-badge" title="Policía Estatal de Coahuila">
                    <img
                      src="/img/logo-policia.png"
                      alt="Policía Estatal de Coahuila"
                      className="app-brand__logo-circulo"
                    />
                  </div>
                  <div className="app-brand__emblema-badge" title="Policía Cibernética Coahuila">
                    <img
                      src="/img/logo-cibernetica.png"
                      alt="Policía Cibernética"
                      className="app-brand__logo-circulo"
                    />
                  </div>
                </div>
              </div>

              <div className="app-brand__texto">
                <span className="app-brand__gobierno">
                  Secretaría de Seguridad Pública · Coahuila
                </span>
                <div className="app-brand__identidad">
                  <span className="app-brand__titulo">Policía Cibernética y Estatal</span>
                  <span className="app-brand__tag">SIPAC</span>
                </div>
              </div>
            </div>

            <div className="app-header__acciones">
              <div className="hdr-telemetry" role="group" aria-label="Telemetría del sistema">
                <time className="hdr-tele-item hdr-reloj" title="Hora oficial local de Coahuila">
                  <span>{clock.hora}</span>
                  <span className="hdr-reloj__fecha">{clock.fecha}</span>
                </time>

                <button
                  type="button"
                  className="hdr-tele-item"
                  onClick={() => {
                    setView("monitor");
                    searchInputRef.current?.focus();
                  }}
                  title="Ir al buscador rápido (Ctrl + K)"
                >
                  <svg
                    width="13"
                    height="13"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2.2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <circle cx="11" cy="11" r="8" />
                    <line x1="21" y1="21" x2="16.65" y2="16.65" />
                  </svg>
                  <span>Buscar</span>
                  <kbd className="btn-spotlight-trigger__kbd">Ctrl K</kbd>
                </button>

                {(stats.lan_urls || []).length > 0 && (
                  <button
                    type="button"
                    className="hdr-tele-item lan-pill"
                    onClick={() => {
                      if (!selectedLanUrl && stats.lan_urls?.length > 0) {
                        setSelectedLanUrl(stats.lan_urls[0]);
                      }
                      setLanModalOpen(true);
                    }}
                    title={`Compartir en red local (${(stats.lan_urls || []).join(" · ")}) — Clic para ver QR e IPs`}
                  >
                    <span className="scan-dot" />
                    <span>{stats.lan_urls[0].replace(/^https?:\/\//, "")}</span>
                  </button>
                )}

                <div
                  className={`hdr-tele-item ${stats.rsshub?.ok ? "ok" : "err"}`}
                  title="Motor local de RSSHub Docker"
                >
                  <span className={`scan-dot ${stats.rsshub?.ok ? "" : "err"}`} />
                  <span>{stats.rsshub?.ok ? "RSS" : "RSS Off"}</span>
                </div>

                <div
                  className={`hdr-tele-item ${stats.ai?.ok ? "ok" : ""}`}
                  title="Motor de clasificación multicriterio v4"
                >
                  <span className={`scan-dot ${stats.ai?.ok ? "" : "err"}`} />
                  <span>{stats.ai?.ok ? "Motor IA" : "Motor Local"}</span>
                </div>

                <button
                  type="button"
                  className="hdr-tele-item"
                  onClick={openSecurityModal}
                  title="Estado de ciberseguridad y bitácora de bloqueos"
                >
                  <svg
                    width="13"
                    height="13"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
                    <path d="m9 12 2 2 4-4" />
                  </svg>
                  <span>Escudo</span>
                </button>

                <button
                  type="button"
                  className="hdr-tele-item btn-tema-toggle"
                  onClick={toggleTema}
                  aria-label="Cambiar tema oscuro o claro"
                  aria-pressed={tema === "oscuro"}
                  title={
                    tema === "oscuro"
                      ? "Cambiar a modo claro (Alt+D)"
                      : "Cambiar a modo oscuro (Alt+D)"
                  }
                >
                  {tema === "oscuro" ? (
                    <svg
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <circle cx="12" cy="12" r="5" />
                      <line x1="12" y1="1" x2="12" y2="3" />
                      <line x1="12" y1="21" x2="12" y2="23" />
                      <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
                      <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
                      <line x1="1" y1="12" x2="3" y2="12" />
                      <line x1="21" y1="12" x2="23" y2="12" />
                      <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
                      <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
                    </svg>
                  ) : (
                    <svg
                      width="14"
                      height="14"
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="2"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      aria-hidden="true"
                    >
                      <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
                    </svg>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>

        <nav className="app-nav" aria-label="Ejes y módulos de patrullaje">
          <div className="app-nav__contenedor">
            <div className="app-nav__enlaces">
              {AXES.map((ax) => (
                <button
                  key={ax || "all"}
                  type="button"
                  className={`app-nav__link ${
                    view === "monitor" && axis === ax ? "app-nav__link--activo" : ""
                  }`}
                  onClick={() => {
                    setView("monitor");
                    setAxis(ax);
                  }}
                >
                  <span>{ax || "Todos los ejes"}</span>
                  <span className="app-nav__badge">
                    {ax ? axisCountMap[ax] || 0 : stats.total}
                  </span>
                </button>
              ))}
              <button
                type="button"
                className={`app-nav__link ${
                  view === "facebook" ? "app-nav__link--activo" : ""
                }`}
                onClick={() => setView("facebook")}
              >
                <span>Mi Página Facebook</span>
                <span className="app-nav__badge">{fbData.posts.length}</span>
              </button>
              <a
                className="app-nav__link"
                href="http://localhost:1200"
                target="_blank"
                rel="noopener noreferrer"
                title="Abrir instancia local de RSSHub en Docker"
              >
                <span>RSSHub Docker</span>
                <span className="app-nav__badge">:1200</span>
              </a>
            </div>

            <div className="app-nav__acciones">
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setWaConfigOpen(true)}
                title={`Chat predeterminado en App Windows: ${waConfig.chatName || waConfig.label} (clic para configurar)`}
              >
                {waConfig.chatName || waConfig.label || "CIBERNETICA SSP 2025"}
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={openBriefing}
                disabled={visibleItems.length === 0}
                title="Generar corte ejecutivo de guardia para WhatsApp (Alt+R)"
              >
                Corte WA
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={exportCsv}
                disabled={visibleItems.length === 0}
                title="Descargar reporte actual en CSV (Excel)"
              >
                CSV
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => loadData(false)}
                disabled={loading || refreshing}
              >
                <svg
                  className={refreshing ? "spin" : ""}
                  width="13"
                  height="13"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <polyline points="23 4 23 10 17 10" />
                  <path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" />
                </svg>
                <span>Actualizar</span>
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={handleScan}
                disabled={scanning}
              >
                {scanning ? "Analizando fuentes..." : "Analizar fuentes"}
              </button>
            </div>
          </div>
        </nav>
      </header>

      <main className="shell">
        {notice && <div className="banner">{notice}</div>}
        {error && <div className="banner error">{error}</div>}

        <section className="command-strip" aria-label="Centro de mando e indicadores operativos">
          <div className="command-strip__meta">
            <div className="command-strip__meta-left">
              <span className="command-strip__pulse" aria-hidden="true" />
              <span>
                Cobertura: <strong>38 municipios de Coahuila</strong>
              </span>
              {stats.auto_scan?.last_scan_at && (
                <span>
                  · Último barrido:{" "}
                  <strong className="mono">{formatDate(stats.auto_scan.last_scan_at)}</strong>
                </span>
              )}
            </div>
            <span>
              Retención caché y BD: <strong className="mono">{keepDays} días</strong>
            </span>
          </div>

          <div className="db-kpis">
            <button
              type="button"
              className="db-kpi db-kpi--link"
              onClick={() => {
                setView("monitor");
                clearAllFilters();
              }}
              title="Restablecer filtros y ver todas las notas"
            >
              <div className="db-kpi__head">
                <span className="db-kpi__label">Notas con evidencia</span>
                <span className="db-kpi__chip mono">Ver todas</span>
              </div>
              <span className="db-kpi__num mono">{stats.with_image}</span>
              <div className="db-kpi__sub">
                <span>{items.length} visibles con filtro actual</span>
              </div>
            </button>

            <button
              type="button"
              className={`db-kpi db-kpi--link db-kpi--alerta ${
                minScore >= 85 ? "db-kpi--activo" : ""
              }`}
              onClick={() => {
                setView("monitor");
                if (minScore >= 85 && maxScore === 100) {
                  setMinScore(0);
                  setMaxScore(100);
                } else {
                  setMinScore(85);
                  setMaxScore(100);
                }
              }}
              title="Filtrar o mostrar alertas críticas reales (score 85+)"
            >
              <div className="db-kpi__head">
                <span className="db-kpi__label">Alertas críticas (85+)</span>
                <span className="db-kpi__chip">Crítico 85+</span>
              </div>
              <span className="db-kpi__num mono">{stats.critical_count || 0}</span>
              <div className="db-kpi__sub">
                <span>
                  {minScore >= 85
                    ? "Filtro activo (clic para quitar)"
                    : `${stats.high_impact || 0} en nivel Alto+ (68+)`}
                </span>
              </div>
            </button>

            <button
              type="button"
              className={`db-kpi db-kpi--link db-kpi--colectivo ${
                scope === "colectivo_masivo" ? "db-kpi--activo" : ""
              }`}
              onClick={() => {
                setView("monitor");
                setScope((prev) => (prev === "colectivo_masivo" ? "" : "colectivo_masivo"));
              }}
              title="Filtrar notas que involucran a múltiples personas o comunidades"
            >
              <div className="db-kpi__head">
                <span className="db-kpi__label">Afectación colectiva / masiva</span>
                <span className="db-kpi__chip mono">2+ personas</span>
              </div>
              <span className="db-kpi__num mono">{stats.collective_count || 0}</span>
              <div className="db-kpi__sub">
                <span>
                  {scope === "colectivo_masivo"
                    ? "Filtro colectivo activo"
                    : "Eventos con múltiple impacto"}
                </span>
              </div>
            </button>

            <button
              type="button"
              className={`db-kpi db-kpi--link ${
                statusFilter === "dispatched" ? "db-kpi--activo" : ""
              }`}
              onClick={() => {
                setView("monitor");
                setStatusFilter((prev) => (prev === "dispatched" ? "" : "dispatched"));
              }}
              title="Filtrar notas ya enviadas al grupo de WhatsApp"
            >
              <div className="db-kpi__head">
                <span className="db-kpi__label">Control de guardia</span>
                <span className="db-kpi__chip mono">Enviadas WA</span>
              </div>
              <span className="db-kpi__num mono">{stats.dispatched_count || 0}</span>
              <div className="db-kpi__sub">
                <span>
                  Prom. <strong className="mono">{stats.avg_score}</strong> ·{" "}
                  <strong className="mono">{cacheFiles}</strong> fotos
                </span>
              </div>
            </button>
          </div>

          {view === "monitor" && (
            <div className="severity-strip" aria-label="Distribución de severidad SIPAC">
              <div className="severity-strip__top">
                <div className="severity-bar" role="presentation">
                  {TIERS.map((tier) => {
                    const cnt = stats.tier_counts?.[tier.key] || 0;
                    const pct =
                      stats.total > 0 ? Math.max(cnt > 0 ? 3 : 0, (cnt / stats.total) * 100) : 0;
                    if (pct <= 0) return null;
                    return (
                      <span
                        key={tier.key}
                        className={`severity-bar__seg ${tier.cls}`}
                        style={{ width: `${pct}%` }}
                        title={`${tier.label}: ${cnt} notas`}
                      />
                    );
                  })}
                </div>
                <div className="severity-toggles">
                  <div className="view-switch" role="group" aria-label="Modo de visualización">
                    <button
                      type="button"
                      className={`view-switch__btn ${layoutMode === "cards" ? "active" : ""}`}
                      onClick={() => changeLayoutMode("cards")}
                      title="Vista en tarjetas editoriales (Alt+V)"
                    >
                      Tarjetas
                    </button>
                    <button
                      type="button"
                      className={`view-switch__btn ${layoutMode === "table" ? "active" : ""}`}
                      onClick={() => changeLayoutMode("table")}
                      title="Vista en tabla táctica de escaneo rápido (Alt+V)"
                    >
                      Tabla
                    </button>
                  </div>
                  <button
                    type="button"
                    className={`tactical-toggle ${hideNoise ? "active" : ""}`}
                    onClick={() => setHideNoise((prev) => !prev)}
                    title="Ocultar notas informativas o promocionales menores a 22"
                  >
                    Ocultar ruido (&lt;22)
                  </button>
                  <button
                    type="button"
                    className={`tactical-toggle ${groupEvents ? "active" : ""}`}
                    onClick={() => setGroupEvents((prev) => !prev)}
                    title="Agrupar el mismo suceso reportado por múltiples páginas (Alt+G)"
                  >
                    Agrupar sucesos
                  </button>
                </div>
              </div>
              <div className="tier-pills">
                {TIERS.map((tier) => {
                  const cnt = stats.tier_counts?.[tier.key] || 0;
                  const isActive = minScore === tier.min && maxScore === tier.max;
                  return (
                    <button
                      key={tier.key}
                      type="button"
                      className={`tier-pill ${tier.cls} ${isActive ? "active" : ""}`}
                      onClick={() => selectTier(tier)}
                    >
                      <span className="tier-pill__dot" />
                      <span>{tier.label}</span>
                      <span className="tier-pill__num mono">{cnt}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </section>

        <div className="workspace">
          <aside className="sidebar">
            <div className="unit-card">
              <div className="unit-card__logos">
                <span className="unit-card__emblema">
                  <img src="/img/logo-cibernetica.png" alt="Policía Cibernética" />
                </span>
                <span className="unit-card__emblema">
                  <img src="/img/logo-policia.png" alt="Policía Estatal" />
                </span>
                <div className="unit-card__info">
                  <span className="unit-card__kicker">SSP Coahuila</span>
                  <span className="unit-card__title">
                    Guardia Estatal y Cibernética
                  </span>
                </div>
              </div>
              <div className="unit-card__quick">
                <button
                  type="button"
                  className={`quick-pill ${activeChips.length === 0 ? "active" : ""}`}
                  onClick={clearAllFilters}
                >
                  Todas
                </button>
                <button
                  type="button"
                  className={`quick-pill ${minScore >= 85 ? "active" : ""}`}
                  onClick={() => setMinScore((prev) => (prev >= 85 ? 0 : 85))}
                >
                  Críticas 85+
                </button>
                <button
                  type="button"
                  className={`quick-pill ${minScore === 68 ? "active" : ""}`}
                  onClick={() => setMinScore((prev) => (prev === 68 ? 0 : 68))}
                >
                  Alto+ 68+
                </button>
                <button
                  type="button"
                  className={`quick-pill ${scope === "colectivo_masivo" ? "active" : ""}`}
                  onClick={() => setScope((prev) => (prev === "colectivo_masivo" ? "" : "colectivo_masivo"))}
                >
                  Masivo / Colectivo
                </button>
                <button
                  type="button"
                  className={`quick-pill ${hours === 2 ? "active" : ""}`}
                  onClick={() => setHours((prev) => (prev === 2 ? 0 : 2))}
                >
                  Últimas 2h
                </button>
                <button
                  type="button"
                  className={`quick-pill ${hours === 6 ? "active" : ""}`}
                  onClick={() => setHours((prev) => (prev === 6 ? 0 : 6))}
                >
                  Últimas 6h
                </button>
                <button
                  type="button"
                  className={`quick-pill ${axis === "Ciberseguridad" ? "active" : ""}`}
                  onClick={() => setAxis((prev) => (prev === "Ciberseguridad" ? "" : "Ciberseguridad"))}
                  title="Ver alertas e incidentes de Ciberseguridad"
                >
                  Ciberseguridad
                </button>
                <button
                  type="button"
                  className={`quick-pill ${
                    q.toLowerCase() === "tendencias / viral / farándula" ? "active" : ""
                  }`}
                  onClick={() => {
                    setHideNoise(false);
                    applyTopicQuery("Tendencias / Viral / Farándula");
                  }}
                  title="Explorar tendencias virales, sociales y farándula de Coahuila"
                >
                  Viral / Farándula
                </button>
              </div>
            </div>

            {view === "monitor" && (
              <>
                <div className="side-group">
                  <h3>
                    Páginas / RSS activos ({(stats.active_sources || []).length})
                  </h3>
                  {(() => {
                    const allSrc = stats.active_sources || [];
                    const isWebSrc = (s) => (s.tags || []).includes("WebRSS");
                    const webCount = allSrc.filter(isWebSrc).length;
                    const fbCount = allSrc.length - webCount;
                    return (
                      <div className="channel-tabs" role="tablist" aria-label="Tipo de fuente">
                        <button
                          type="button"
                          className={`channel-tab ${sourceChannel === "all" ? "active" : ""}`}
                          onClick={() => setSourceChannel("all")}
                        >
                          Todas ({allSrc.length})
                        </button>
                        <button
                          type="button"
                          className={`channel-tab ${sourceChannel === "fb" ? "active" : ""}`}
                          onClick={() => setSourceChannel("fb")}
                        >
                          Facebook ({fbCount})
                        </button>
                        <button
                          type="button"
                          className={`channel-tab ${sourceChannel === "web" ? "active" : ""}`}
                          onClick={() => setSourceChannel("web")}
                        >
                          Web RSS ({webCount})
                        </button>
                      </div>
                    );
                  })()}
                  <input
                    type="search"
                    className="side-filter-input"
                    value={sourceQuery}
                    onChange={(e) => setSourceQuery(e.target.value)}
                    placeholder="Filtrar página o municipio..."
                    aria-label="Filtrar páginas activas"
                  />
                  <div className="nav-list nav-list--scroll">
                    {(stats.active_sources || [])
                      .filter((src) => {
                        const isWeb = (src.tags || []).includes("WebRSS");
                        if (sourceChannel === "web" && !isWeb) return false;
                        if (sourceChannel === "fb" && isWeb) return false;
                        if (!sourceQuery.trim()) return true;
                        const norm = (s) =>
                          String(s || "")
                            .normalize("NFD")
                            .replace(/[\u0300-\u036f]/g, "")
                            .toLowerCase();
                        const needle = norm(sourceQuery.trim());
                        return (
                          norm(src.name).includes(needle) ||
                          (src.tags || []).some((t) => norm(t).includes(needle))
                        );
                      })
                      .map((src) => {
                        const isWeb = (src.tags || []).includes("WebRSS");
                        return (
                          <button
                            key={src.name}
                            type="button"
                            className={`nav-btn ${source === src.name ? "active" : ""}`}
                            onClick={() => setSource(source === src.name ? "" : src.name)}
                            title={src.url || src.name}
                          >
                            <span className="nav-btn__label">
                              {src.name.replace(/^(?:Facebook|Web RSS)\s*—\s*/i, "")}
                            </span>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: "4px" }}>
                              {isWeb && <span className="nav-btn__tag mono">WEB</span>}
                              <span className="nav-count mono">{src.count}</span>
                            </span>
                          </button>
                        );
                      })}
                  </div>
                </div>

                <div className="side-group">
                  <h3>Región y Municipio (38)</h3>
                  <div className="region-pills" role="group" aria-label="Regiones de Coahuila">
                    {(stats.by_region && stats.by_region.length > 0
                      ? stats.by_region
                      : [
                          { region: "Sureste", count: 0 },
                          { region: "Laguna", count: 0 },
                          { region: "Centro", count: 0 },
                          { region: "Carbonífera", count: 0 },
                          { region: "Norte", count: 0 },
                        ]
                    ).map((reg) => (
                      <button
                        key={reg.region}
                        type="button"
                        className={`region-pill ${region === reg.region && !place ? "active" : ""}`}
                        onClick={() => {
                          setPlace("");
                          setRegion((prev) => (prev === reg.region ? "" : reg.region));
                        }}
                        title={`Filtrar Región ${reg.region}`}
                      >
                        <span>{reg.region}</span>
                        <span className="mono">{reg.count}</span>
                      </button>
                    ))}
                  </div>
                  <select
                    className="select"
                    value={place}
                    onChange={(e) => {
                      setRegion("");
                      setPlace(e.target.value);
                    }}
                    style={{ marginBottom: "8px" }}
                  >
                    <option value="">Todos (38 municipios · {stats.total})</option>
                    <option value="COAHUILA">
                      COAHUILA (Estatal · {placeCountMap["COAHUILA"] || 0})
                    </option>
                    <option value="CIBERSEGURIDAD">
                      CIBERSEGURIDAD (Incidentes Ciber · {placeCountMap["CIBERSEGURIDAD"] || 0})
                    </option>
                    <option value="NACIONAL">
                      NACIONAL (Patrullaje Federal · {placeCountMap["NACIONAL"] || 0})
                    </option>
                    {municipalities.map((m) => (
                      <option key={m} value={m}>
                        {m} ({placeCountMap[m] || 0})
                      </option>
                    ))}
                  </select>
                  {(stats.by_place || []).length > 0 && (
                    <div className="nav-list nav-list--scroll">
                      {(stats.by_place || []).map((p) => (
                        <button
                          key={p.place}
                          type="button"
                          className={`nav-btn ${place === p.place ? "active" : ""}`}
                          onClick={() => {
                            setRegion("");
                            setPlace(place === p.place ? "" : p.place);
                          }}
                        >
                          <span className="nav-btn__label">{p.place}</span>
                          <span className="nav-count mono">{p.count}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                <div className="side-group">
                  <h3>Temas detectados</h3>
                  {stats.top_topics.length === 0 ? (
                    <p style={{ margin: 0, fontSize: "0.78rem", color: "var(--color-texto-tenue)" }}>
                      Sin temas etiquetados aún.
                    </p>
                  ) : (
                    <div className="topic-cloud">
                      {stats.top_topics.map((t) => {
                        const active = q.toLowerCase() === t.topic.toLowerCase();
                        return (
                          <button
                            key={t.topic}
                            type="button"
                            className={`topic-tag ${active ? "active" : ""}`}
                            onClick={() => applyTopicQuery(t.topic)}
                          >
                            <span>{t.topic}</span>
                            <span className="mono">({t.count})</span>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </>
            )}
          </aside>

          <section>
            {view === "monitor" ? (
              <>
                <div className="toolbar">
                  <div className="toolbar-top">
                    <div className="search-box">
                      <svg
                        className="search-box__icon"
                        width="15"
                        height="15"
                        viewBox="0 0 24 24"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="2.2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        aria-hidden="true"
                      >
                        <circle cx="11" cy="11" r="8" />
                        <line x1="21" y1="21" x2="16.65" y2="16.65" />
                      </svg>
                      <input
                        ref={searchInputRef}
                        className="input"
                        type="search"
                        placeholder="Buscar por municipio, palabra clave, página o tema (Ctrl+K)..."
                        value={searchInput}
                        onChange={(e) => setSearchInput(e.target.value)}
                      />
                      {searchInput && (
                        <button
                          type="button"
                          className="search-box__clear"
                          onClick={() => {
                            setSearchInput("");
                            setQ("");
                            searchInputRef.current?.focus();
                          }}
                          aria-label="Limpiar búsqueda"
                          title="Limpiar búsqueda"
                        >
                          ×
                        </button>
                      )}
                    </div>
                    <button
                      type="button"
                      className="btn btn-outline"
                      onClick={clearAllFilters}
                      disabled={activeChips.length === 0}
                    >
                      Limpiar filtros
                    </button>
                  </div>
                  <div className="toolbar-controls">
                    <select
                      className="select"
                      value={source}
                      onChange={(e) => setSource(e.target.value)}
                      aria-label="Filtrar por página"
                    >
                      <option value="">Todas las páginas ({stats.total})</option>
                      {(stats.by_source || []).map((s) => (
                        <option key={s.source} value={s.source}>
                          {s.source} ({s.count})
                        </option>
                      ))}
                    </select>
                    <select
                      className="select"
                      value={hours}
                      onChange={(e) => setHours(Number(e.target.value))}
                      aria-label="Filtrar por fecha"
                    >
                      <option value={0}>Fecha: Todas (≤{keepDays} días)</option>
                      <option value={6}>Últimas 6 horas</option>
                      <option value={24}>Últimas 24 horas</option>
                      <option value={72}>Últimos 3 días</option>
                      <option value={168}>Últimos 7 días</option>
                      <option value={240}>Últimos 10 días</option>
                    </select>
                    <select
                      className="select"
                      value={scope}
                      onChange={(e) => setScope(e.target.value)}
                      aria-label="Filtrar por alcance poblacional"
                    >
                      <option value="">Alcance: Todos</option>
                      <option value="colectivo_masivo">Masivo / Colectivo (2+ personas)</option>
                      <option value="Masivo">Masivo (escuelas / fraudes / ataques)</option>
                      <option value="Colectivo">Colectivo (3+ detenidos / víctimas)</option>
                      <option value="Múltiple">Múltiple (2 personas)</option>
                      <option value="Individual">Individual (1 persona)</option>
                      <option value="Informativo">Informativo / Opinión</option>
                    </select>
                    <select
                      className="select"
                      value={minScore >= 85 && maxScore === 100 ? 85 : minScore >= 68 && maxScore === 100 ? 68 : minScore >= 45 && maxScore === 100 ? 45 : 0}
                      onChange={(e) => {
                        setMinScore(Number(e.target.value));
                        setMaxScore(100);
                      }}
                      aria-label="Filtrar por impacto"
                    >
                      <option value={0}>Impacto: Todos</option>
                      <option value={45}>Medio+ (45+)</option>
                      <option value={68}>Alto+ (68+)</option>
                      <option value={85}>Crítico (85+)</option>
                    </select>
                    <select
                      className="select"
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                      aria-label="Filtrar por estado de guardia"
                    >
                      <option value="">Guardia: Todas</option>
                      <option value="pending">Pendientes de envío</option>
                      <option value="dispatched">Enviadas WA ({stats.dispatched_count || 0})</option>
                      <option value="reviewed">Revisadas</option>
                    </select>
                    <select
                      className="select"
                      value={sort}
                      onChange={(e) => setSort(e.target.value)}
                      aria-label="Ordenar notas"
                    >
                      <option value="recent_relevant">Orden: Recientes + Relevancia</option>
                      <option value="recent">Orden: Más recientes</option>
                      <option value="impact">Orden: Mayor relevancia</option>
                      <option value="oldest">Orden: Más antiguos</option>
                      <option value="source">Orden: Por página</option>
                    </select>
                    <label className="check-pill">
                      <input
                        type="checkbox"
                        checked={onlyMatched}
                        onChange={(e) => setOnlyMatched(e.target.checked)}
                      />
                      <span>Solo alertas</span>
                    </label>
                  </div>
                </div>

                <div className="active-filters">
                  <div className="active-filters__summary">
                    <span>
                      Mostrando <strong className="mono">{visibleItems.length}</strong>{" "}
                      {groupEvents && visibleItems.length !== items.length
                        ? `sucesos (${items.length} notas) `
                        : ""}
                      de <strong className="mono">{stats.total}</strong> notas
                    </span>
                    {refreshing && <span className="active-filters__sync">Actualizando...</span>}
                  </div>
                  {activeChips.length > 0 && (
                    <div className="active-filters__chips">
                      {activeChips.map((chip) => (
                        <button
                          key={chip.key}
                          type="button"
                          className="filter-chip"
                          onClick={chip.onClear}
                          title="Quitar filtro"
                        >
                          <span>{chip.label}</span>
                          <span aria-hidden="true">×</span>
                        </button>
                      ))}
                      <button
                        type="button"
                        className="filter-chip filter-chip--reset"
                        onClick={clearAllFilters}
                      >
                        Quitar todos
                      </button>
                    </div>
                  )}
                </div>

                {loading ? (
                  <div className="empty">Cargando notas de patrullaje...</div>
                ) : visibleItems.length === 0 ? (
                  <div className="empty">
                    <p style={{ margin: "0 0 12px" }}>
                      No hay notas con los filtros actuales.
                    </p>
                    <div style={{ display: "flex", justifyContent: "center", gap: "8px", flexWrap: "wrap" }}>
                      {activeChips.length > 0 && (
                        <button
                          type="button"
                          className="btn btn-outline"
                          onClick={clearAllFilters}
                        >
                          Limpiar filtros
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn btn-primary"
                        onClick={handleScan}
                        disabled={scanning}
                      >
                        {scanning ? "Analizando fuentes..." : "Analizar fuentes"}
                      </button>
                    </div>
                  </div>
                ) : layoutMode === "table" ? (
                  <div className="tactical-table-wrap">
                    <table className="tactical-table">
                      <thead>
                        <tr>
                          <th>Score</th>
                          <th>Municipio / Eje</th>
                          <th>Alcance</th>
                          <th>Suceso y dictamen</th>
                          <th>Fuente / Hora</th>
                          <th>Acciones</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleItems.map((item) => {
                          const prio = priorityInfo(item.score);
                          const imgSrc = itemMediaUrl(item.uid);
                          const cleanTitle = cleanDisplayTitle(item.title);
                          const ts = item.published_at || item.published || item.created_at;
                          const itemPlace = item.place || "COAHUILA";
                          const itemAxis = item.axis || "Estatal";
                          const corroCount = item.corroborated_count || 1;
                          const bd = item.breakdown || {};
                          return (
                            <tr key={item.uid} className={prio.rowCls}>
                              <td>
                                <button
                                  type="button"
                                  className={`tbl-score-btn ${prio.tone}`}
                                  onClick={() => setDetailItem(item)}
                                  title="Ver expediente y desglose multicriterio"
                                >
                                  <strong>{item.score}</strong>
                                  <span>{prio.label}</span>
                                </button>
                              </td>
                              <td>
                                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                                  <button
                                    type="button"
                                    className="kicker-btn"
                                    style={{ textAlign: "left" }}
                                    onClick={() => setPlace(place === itemPlace ? "" : itemPlace)}
                                  >
                                    {itemPlace}
                                  </button>
                                  <button
                                    type="button"
                                    className={`kicker-btn kicker-btn--axis ${
                                      itemAxis === "Ciberseguridad"
                                        ? "kicker-btn--ciber"
                                        : itemAxis === "Federal"
                                        ? "kicker-btn--federal"
                                        : ""
                                    }`}
                                    style={{ textAlign: "left" }}
                                    onClick={() => setAxis(axis === itemAxis ? "" : itemAxis)}
                                  >
                                    {itemAxis}
                                  </button>
                                </div>
                              </td>
                              <td>
                                <div style={{ display: "flex", flexDirection: "column", gap: 3 }}>
                                  <button
                                    type="button"
                                    className={`kicker-btn ${
                                      item.scope === "Masivo"
                                        ? "kicker-btn--masivo"
                                        : item.scope === "Colectivo"
                                        ? "kicker-btn--colectivo"
                                        : ""
                                    }`}
                                    style={{ textAlign: "left" }}
                                    onClick={() =>
                                      setScope(scope === item.scope ? "" : item.scope || "")
                                    }
                                  >
                                    {item.scope || "Informativo"}
                                  </button>
                                  {corroCount >= 2 && (
                                    <span className="kicker-corro" style={{ marginLeft: 0, width: "fit-content" }}>
                                      ×{corroCount} medios
                                    </span>
                                  )}
                                </div>
                              </td>
                              <td>
                                <div className="tbl-event-cell">
                                  {imgSrc && (
                                    <img
                                      className="tbl-thumb"
                                      src={imgSrc}
                                      alt=""
                                      loading="lazy"
                                      onClick={() => setDetailItem(item)}
                                    />
                                  )}
                                  <div style={{ minWidth: 0, flex: 1 }}>
                                    <a
                                      className="tbl-title"
                                      href={safeExternalUrl(item.url)}
                                      target="_blank"
                                      rel="noopener noreferrer"
                                    >
                                      {cleanTitle}
                                    </a>
                                    {item.ai_reason && (
                                      <div className="tbl-reason">{item.ai_reason}</div>
                                    )}
                                    {(bd.alcance > 0 || bd.severidad > 0) && (
                                      <div
                                        className="score-micro"
                                        style={{ marginTop: 5, maxWidth: 220 }}
                                        onClick={() => setDetailItem(item)}
                                        title={`Alcance ${bd.alcance || 0} · Severidad ${bd.severidad || 0} · Urgencia ${bd.urgencia || 0} · Territorio ${bd.territorio || 0} · Confirmación ${bd.confirmacion || 0}`}
                                      >
                                        <span className="score-micro__seg bf-alcance" style={{ width: `${Math.max(2, bd.alcance || 0)}%` }} />
                                        <span className="score-micro__seg bf-severidad" style={{ width: `${Math.max(2, bd.severidad || 0)}%` }} />
                                        <span className="score-micro__seg bf-urgencia" style={{ width: `${Math.max(2, bd.urgencia || 0)}%` }} />
                                        <span className="score-micro__seg bf-territorio" style={{ width: `${Math.max(2, bd.territorio || 0)}%` }} />
                                        <span className="score-micro__seg bf-confirmacion" style={{ width: `${Math.max(2, bd.confirmacion || 0)}%` }} />
                                      </div>
                                    )}
                                  </div>
                                </div>
                              </td>
                              <td>
                                <div className="time-stack">
                                  <button
                                    type="button"
                                    className="kicker-btn"
                                    style={{ textAlign: "left" }}
                                    onClick={() => setSource(source === item.source ? "" : item.source)}
                                  >
                                    {(item.source || "").replace(/^Facebook —\s*/i, "")}
                                  </button>
                                  <span className="time-abs mono">{formatRelative(ts)} · {formatDate(ts)}</span>
                                </div>
                              </td>
                              <td>
                                <div className="card-foot-actions">
                                  <button
                                    type="button"
                                    className="btn btn-outline btn-compact"
                                    onClick={() => openFicha(item)}
                                  >
                                    Ficha
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-outline btn-compact"
                                    onClick={() => copyImageForWhatsApp(item)}
                                  >
                                    {quickCopiedId === `foto_${item.uid}` ? "Foto ✓" : "Foto"}
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-wa btn-compact"
                                    onClick={() => sendToWhatsAppWithImage(item)}
                                  >
                                    Enviar ↗
                                  </button>
                                </div>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className={`feed-grid ${refreshing ? "feed-grid--syncing" : ""}`}>
                    {visibleItems.map((item) => {
                      const prio = priorityInfo(item.score);
                      const imgSrc = itemMediaUrl(item.uid);
                      const cleanTitle = cleanDisplayTitle(item.title);
                      const cleanSummary = extraSummary(cleanTitle, stripEmojis(item.summary));
                      const ts = item.published_at || item.published || item.created_at;
                      const itemPlace = item.place || "COAHUILA";
                      const itemAxis = item.axis || "Estatal";
                      const corroCount = item.corroborated_count || 1;
                      const siblings = item._collapsed_siblings || [];
                      const isExpanded = !!expandedClusters[item.uid];
                      const isDispatched = item.status === "dispatched";
                      const isReviewed = item.status === "reviewed";
                      const bd = item.breakdown || {};
                      return (
                        <article
                          key={item.uid}
                          className={`card ${prio.cardCls} ${isDispatched ? "card--dispatched" : ""}`}
                        >
                          {imgSrc && (
                            <div className="card-media">
                              <img
                                src={imgSrc}
                                alt={cleanTitle}
                                loading="lazy"
                                onClick={() => setDetailItem(item)}
                                style={{ cursor: "pointer" }}
                                onError={(e) => {
                                  if (!e.currentTarget.dataset.fb && item.image) {
                                    e.currentTarget.dataset.fb = "1";
                                    e.currentTarget.src = proxyFallbackUrl(item.image);
                                  }
                                }}
                              />
                              <button
                                type="button"
                                className="media-place-badge"
                                onClick={() => setPlace(place === itemPlace ? "" : itemPlace)}
                                title={`Filtrar por ${itemPlace}`}
                              >
                                {itemPlace}
                              </button>
                              <button
                                type="button"
                                className={`score-stamp ${prio.tone}`}
                                onClick={() => setDetailItem(item)}
                                title="Ver expediente y desglose multicriterio"
                              >
                                <span className="score-stamp__lvl">{prio.label}</span>
                                <span className="score-stamp__num">{item.score}</span>
                              </button>
                              {isDispatched && (
                                <span className="media-status-badge">ENVIADA</span>
                              )}
                            </div>
                          )}

                          <div className="card-body">
                            <div className="card-kicker">
                              <button
                                type="button"
                                className={`kicker-btn kicker-btn--axis ${
                                  itemAxis === "Ciberseguridad"
                                    ? "kicker-btn--ciber"
                                    : itemAxis === "Federal"
                                    ? "kicker-btn--federal"
                                    : ""
                                }`}
                                onClick={() => setAxis(axis === itemAxis ? "" : itemAxis)}
                                title={`Filtrar por eje ${itemAxis}`}
                              >
                                {itemAxis}
                              </button>
                              {item.scope && (
                                <>
                                  <span className="kicker-sep">·</span>
                                  <button
                                    type="button"
                                    className={`kicker-btn ${
                                      item.scope === "Masivo"
                                        ? "kicker-btn--masivo"
                                        : item.scope === "Colectivo"
                                        ? "kicker-btn--colectivo"
                                        : ""
                                    }`}
                                    onClick={() => setScope(scope === item.scope ? "" : item.scope)}
                                    title={`Filtrar por alcance ${item.scope}`}
                                  >
                                    Alcance {item.scope}
                                  </button>
                                </>
                              )}
                              {item.source && (
                                <>
                                  <span className="kicker-sep">·</span>
                                  <button
                                    type="button"
                                    className="kicker-btn"
                                    onClick={() => setSource(source === item.source ? "" : item.source)}
                                    title={`Filtrar por ${item.source}`}
                                  >
                                    {item.source.replace(/^Facebook —\s*/i, "")}
                                  </button>
                                </>
                              )}
                              {isReviewed && (
                                <>
                                  <span className="kicker-sep">·</span>
                                  <span className="kicker-reviewed">Revisada</span>
                                </>
                              )}
                              {corroCount >= 2 && (
                                <button
                                  type="button"
                                  className="kicker-corro"
                                  onClick={() =>
                                    siblings.length > 0
                                      ? setExpandedClusters((p) => ({
                                          ...p,
                                          [item.uid]: !p[item.uid],
                                        }))
                                      : setDetailItem(item)
                                  }
                                  title="Suceso confirmado por múltiples medios"
                                >
                                  ×{corroCount} medios
                                </button>
                              )}
                            </div>

                            <h3 className="card-title">
                              <a
                                href={safeExternalUrl(item.url)}
                                target="_blank"
                                rel="noopener noreferrer"
                              >
                                {cleanTitle}
                              </a>
                            </h3>

                            {cleanSummary && (
                              <p className="card-summary">
                                {cleanSummary.slice(0, 210)}
                              </p>
                            )}

                            {(bd.alcance > 0 || bd.severidad > 0 || bd.territorio > 0) && (
                              <button
                                type="button"
                                className="score-micro"
                                onClick={() => setDetailItem(item)}
                                title={`Desglose score ${item.score}: Alcance ${bd.alcance || 0} · Severidad ${bd.severidad || 0} · Urgencia ${bd.urgencia || 0} · Territorio ${bd.territorio || 0} · Confirmación ${bd.confirmacion || 0}`}
                                aria-label="Ver desglose de puntaje"
                              >
                                <span className="score-micro__seg bf-alcance" style={{ width: `${Math.max(2, bd.alcance || 0)}%` }} />
                                <span className="score-micro__seg bf-severidad" style={{ width: `${Math.max(2, bd.severidad || 0)}%` }} />
                                <span className="score-micro__seg bf-urgencia" style={{ width: `${Math.max(2, bd.urgencia || 0)}%` }} />
                                <span className="score-micro__seg bf-territorio" style={{ width: `${Math.max(2, bd.territorio || 0)}%` }} />
                                <span className="score-micro__seg bf-confirmacion" style={{ width: `${Math.max(2, bd.confirmacion || 0)}%` }} />
                              </button>
                            )}

                            {siblings.length > 0 && (
                              <div className="sibling-box">
                                <button
                                  type="button"
                                  className="sibling-toggle"
                                  onClick={() =>
                                    setExpandedClusters((p) => ({
                                      ...p,
                                      [item.uid]: !p[item.uid],
                                    }))
                                  }
                                >
                                  <span>
                                    {isExpanded ? "Ocultar" : "Ver"} otras{" "}
                                    <strong className="mono">{siblings.length}</strong>{" "}
                                    {siblings.length === 1 ? "publicación" : "publicaciones"} de este suceso
                                  </span>
                                  <span>{isExpanded ? "▲" : "▼"}</span>
                                </button>
                                {isExpanded && (
                                  <div className="sibling-list">
                                    {siblings.map((sib) => (
                                      <a
                                        key={sib.uid}
                                        className="sibling-link"
                                        href={safeExternalUrl(sib.url)}
                                        target="_blank"
                                        rel="noopener noreferrer"
                                      >
                                        <span>{sib.source.replace(/^Facebook —\s*/i, "")}</span>
                                        <span className="mono">Score {sib.score} ↗</span>
                                      </a>
                                    ))}
                                  </div>
                                )}
                              </div>
                            )}

                            {item.ai_reason && (
                              <div className="reason-line">
                                <span className="reason-pill">Síntesis</span>
                                {item.ai_reason}
                              </div>
                            )}

                            {(item.matched || []).length > 0 && (
                              <div className="meta-foot-tags" aria-label="Temas detectados">
                                {(item.matched || []).slice(0, 2).map((topic) => (
                                  <button
                                    key={topic}
                                    type="button"
                                    className={`topic-inline ${
                                      q.toLowerCase() === topic.toLowerCase() ? "active" : ""
                                    }`}
                                    onClick={() => applyTopicQuery(topic)}
                                    title={`Filtrar por "${topic}"`}
                                  >
                                    #{topic}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>

                          <div className="card-foot">
                            <div className="time-stack">
                              <span className="time-rel">{formatRelative(ts)}</span>
                              <span className="time-abs mono">{formatDate(ts)}</span>
                            </div>
                            <div className="card-foot-actions">
                              <button
                                type="button"
                                className="btn btn-outline btn-compact"
                                onClick={() => openFicha(item)}
                                title="Editar descripción, ver expediente o descargar foto"
                              >
                                Ficha
                              </button>
                              <button
                                type="button"
                                className="btn btn-outline btn-compact"
                                onClick={() => copyImageForWhatsApp(item)}
                                title="Copiar fotografía pura al portapapeles para pegar con Ctrl+V en WhatsApp"
                              >
                                {quickCopiedId === `foto_${item.uid}` ? "Foto ✓" : "Foto"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-outline btn-compact"
                                onClick={() => copyTextForWhatsApp(item)}
                                title="Copiar texto de alerta y enlace para WhatsApp"
                              >
                                {quickCopiedId === `txt_${item.uid}` ? "Texto ✓" : "Texto"}
                              </button>
                              <button
                                type="button"
                                className="btn btn-wa btn-compact"
                                onClick={() => sendToWhatsAppWithImage(item)}
                                title={`Enviar fotografía + texto a ${waConfig.label}`}
                              >
                                Enviar ↗
                              </button>
                            </div>
                          </div>
                        </article>
                      );
                    })}
                  </div>
                )}
              </>
            ) : (
              <>
                {fbData.error && (
                  <div className="banner error">
                    Error leyendo publicaciones de Facebook: {fbData.error}
                  </div>
                )}
                {loading ? (
                  <div className="empty">Cargando publicaciones de Facebook...</div>
                ) : fbData.posts.length === 0 ? (
                  <div className="empty">
                    No hay publicaciones en la página {fbData.page_id}.
                  </div>
                ) : (
                  <div className="feed-grid">
                    {fbData.posts.map((post) => (
                      <article key={post.id} className="card card--med">
                        {post.full_picture && (
                          <div className="card-media">
                            <img
                              src={post.full_picture}
                              alt="Publicación de Facebook"
                              loading="lazy"
                            />
                          </div>
                        )}
                        <div className="card-body">
                          <div className="card-meta">
                            <span className="tag tag-place">Página FB</span>
                            <span
                              className="mono"
                              style={{ fontSize: "0.76rem", color: "var(--color-texto-tenue)" }}
                            >
                              {formatDate(post.created_time)}
                            </span>
                          </div>
                          <p
                            className="card-summary"
                            style={{ color: "var(--color-texto)", whiteSpace: "pre-line" }}
                          >
                            {stripEmojis(post.message) || "(Publicación sin texto)"}
                          </p>
                        </div>
                        <div className="card-foot">
                          <span className="mono">ID: {post.id.split("_").pop()}</span>
                          {post.permalink_url && (
                            <a
                              href={safeExternalUrl(post.permalink_url)}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="btn btn-outline"
                            >
                              Abrir en Facebook
                            </a>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      </main>

      <footer className="pie">
        <div className="pie__contenedor">
          <div className="pie__brand">
            <div className="pie__logos">
              <img
                src="/img/OYSC.png"
                alt="Orden y Seguridad Coahuila"
                className="pie__logo"
              />
              <img
                src="/img/logo-policia.png"
                alt="Policía Estatal de Coahuila"
                className="pie__logo"
              />
              <img
                src="/img/logo-cibernetica.png"
                alt="Policía Cibernética Coahuila"
                className="pie__logo"
              />
            </div>
            <div>
              <p className="pie__titulo">
                Policía Cibernética Estatal · Secretaría de Seguridad Pública de Coahuila
              </p>
              <p className="pie__sub">
                SIPAC · Sistema de Inteligencia y Patrullaje Cibernético · Retención automática de imágenes y notas ({keepDays} días) · Atajos:{" "}
                <span className="mono">Ctrl+K</span> buscar · <span className="mono">Alt+R</span> corte · <span className="mono">Alt+G</span> agrupar · <span className="mono">Alt+D</span> tema
              </p>
            </div>
          </div>
          <p className="pie__version mono">SIPAC Coahuila v3.0</p>
        </div>
      </footer>

      {fichaItem && (
        <div className="modal-backdrop" onClick={() => setFichaItem(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="Policía Cibernética"
                  className="modal-head__logo"
                />
                <h2>Ficha de envío — Grupo de WhatsApp</h2>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setFichaItem(null)}
              >
                Cerrar
              </button>
            </div>

            <div className="modal-body">
              <div className="ficha-block">
                <div className="ficha-label">
                  <span>1. Imagen de la nota</span>
                  <span>{fichaItem.publisher || fichaItem.source}</span>
                </div>
                {fichaItem.uid && (
                  <img
                    ref={fichaImgRef}
                    className="ficha-img"
                    src={itemMediaUrl(fichaItem.uid)}
                    alt={stripEmojis(fichaItem.title)}
                    onError={(e) => {
                      if (!e.currentTarget.dataset.fb && fichaItem.image) {
                        e.currentTarget.dataset.fb = "1";
                        e.currentTarget.src = proxyFallbackUrl(fichaItem.image);
                      }
                    }}
                  />
                )}
                <div className="ficha-actions-row">
                  <button
                    type="button"
                    className="btn btn-outline"
                    onClick={copyFichaImage}
                  >
                    1. Copiar Foto
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline"
                    onClick={copyFichaTextAndLink}
                  >
                    2. Copiar Texto + Link
                  </button>
                  <a
                    className="btn btn-outline"
                    href={itemPngUrl(fichaItem.uid)}
                    download={`nota-${(fichaItem.place || "coahuila").toLowerCase()}.png`}
                  >
                    Descargar PNG
                  </a>
                  {typeof navigator !== "undefined" && typeof navigator.share === "function" && (
                    <button
                      type="button"
                      className="btn btn-outline"
                      onClick={() => shareNativeWithImage(fichaItem, fichaText)}
                    >
                      Enviar Foto+Texto
                    </button>
                  )}
                </div>
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>2. Lugar y descripción (editable, sin emojis)</span>
                  <span>{fichaItem.place || "COAHUILA"}</span>
                </div>
                <textarea
                  className="textarea"
                  rows={3}
                  value={fichaText}
                  onChange={(e) => setFichaText(e.target.value)}
                />
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>3. Link de la nota</span>
                  <button
                    type="button"
                    className="sibling-toggle"
                    style={{ width: "auto" }}
                    onClick={() => setWaConfigOpen(true)}
                  >
                    Destino: {waConfig.chatName || waConfig.label} ({waConfig.mode === "web" ? "Web" : waConfig.mode === "group" ? "Grupo App" : "App Windows"}) ⚙
                  </button>
                </div>
                <div className="ficha-link-box mono">{fichaItem.url}</div>
              </div>

              {fichaStatus && (
                <div className="banner" style={{ marginBottom: 0 }}>
                  {fichaStatus}
                </div>
              )}
            </div>

            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => {
                  const target = fichaItem;
                  setFichaItem(null);
                  setDetailItem(target);
                }}
              >
                Ver Expediente
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={copyFichaImage}
              >
                Copiar Foto
              </button>
              <button
                type="button"
                className="btn btn-wa"
                onClick={() => sendToWhatsAppWithImage(fichaItem, fichaText)}
              >
                Enviar a Chat Novedad ↗
              </button>
            </div>
          </div>
        </div>
      )}

      {detailItem && (
        <div className="modal-backdrop" onClick={() => setDetailItem(null)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="Policía Cibernética"
                  className="modal-head__logo"
                />
                <h2>
                  Expediente Multicriterio · {priorityInfo(detailItem.score).label} ({detailItem.score}/100)
                </h2>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setDetailItem(null)}
              >
                Cerrar
              </button>
            </div>

            <div className="modal-body">
              <div className="detail-top-grid">
                <div className="ficha-block" style={{ margin: 0 }}>
                  <div className="ficha-label">
                    <span>Evidencia gráfica</span>
                    <span>{detailItem.place || "COAHUILA"}</span>
                  </div>
                  <img
                    className="ficha-img"
                    src={itemMediaUrl(detailItem.uid)}
                    alt={stripEmojis(detailItem.title)}
                    onError={(e) => {
                      if (!e.currentTarget.dataset.fb && detailItem.image) {
                        e.currentTarget.dataset.fb = "1";
                        e.currentTarget.src = proxyFallbackUrl(detailItem.image);
                      }
                    }}
                  />
                  <div className="meta-tags">
                    <span className="tag tag-place">{detailItem.place || "COAHUILA"}</span>
                    <span className={axisTagClass(detailItem.axis)}>{detailItem.axis || "Estatal"}</span>
                    {detailItem.scope && (
                      <span className={scopeTagClass(detailItem.scope)}>
                        Alcance: {detailItem.scope}
                      </span>
                    )}
                    {detailItem.stage_label && (
                      <span className="tag">{detailItem.stage_label}</span>
                    )}
                    <span className="tag tag-fb">
                      {(detailItem.source || "").replace(/^Facebook —\s*/i, "")}
                    </span>
                  </div>
                </div>

                <div className="ficha-block" style={{ margin: 0 }}>
                  <div className="ficha-label">
                    <span>Desglose de evaluación (5 criterios)</span>
                    <span className="mono">{detailItem.score} / 100 pts</span>
                  </div>
                  <div className="breakdown-grid">
                    {BREAKDOWN_META.map((dim) => {
                      const val = Number(detailItem.breakdown?.[dim.key] ?? 0);
                      const pct = Math.max(0, Math.min(100, Math.round((val / dim.max) * 100)));
                      return (
                        <div key={dim.key} className="breakdown-row">
                          <div className="breakdown-row__head">
                            <span>{dim.label}</span>
                            <span className="mono">
                              {val} / {dim.max}
                            </span>
                          </div>
                          <div className="breakdown-track">
                            <div
                              className={`breakdown-fill ${dim.cls}`}
                              style={{ width: `${pct}%` }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                  {detailItem.criteria?.length > 0 && (
                    <div className="criteria-row" style={{ marginTop: "10px" }}>
                      {detailItem.criteria.map((c) => (
                        <span key={c} className="criteria-pill">
                          {c}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Contenido completo de la publicación</span>
                  <span className="mono">
                    {formatDate(detailItem.published_at || detailItem.published || detailItem.created_at)}
                  </span>
                </div>
                <h3 style={{ margin: "0 0 8px", fontSize: "1rem", color: "var(--color-texto)" }}>
                  {stripEmojis(detailItem.title)}
                </h3>
                {stripEmojis(detailItem.summary) && (
                  <p style={{ margin: "0 0 10px", fontSize: "0.86rem", color: "var(--color-texto-suave)", lineHeight: 1.55 }}>
                    {stripEmojis(detailItem.summary)}
                  </p>
                )}
                {detailItem.ai_reason && (
                  <div className="reason-line">
                    <span className="reason-pill">Síntesis</span>
                    {detailItem.ai_reason}
                  </div>
                )}
              </div>

              {(detailItem.corroborated_sources || []).length > 0 && (
                <div className="ficha-block">
                  <div className="ficha-label">
                    <span>Corroboración en otros medios ({detailItem.corroborated_sources.length})</span>
                  </div>
                  <div className="sibling-list">
                    {detailItem.corroborated_sources.map((sib) => (
                      <a
                        key={sib.uid}
                        className="sibling-link"
                        href={safeExternalUrl(sib.url)}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        <span>{sib.source.replace(/^Facebook —\s*/i, "")}</span>
                        <span className="mono">
                          Score {sib.score} · {formatRelative(sib.published_at)} ↗
                        </span>
                      </a>
                    ))}
                  </div>
                </div>
              )}
            </div>

            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-outline"
                onClick={() =>
                  markItemStatus(
                    detailItem.uid,
                    detailItem.status === "reviewed" ? "detected" : "reviewed"
                  )
                }
              >
                {detailItem.status === "reviewed" ? "Quitar revisada" : "Marcar revisada"}
              </button>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() =>
                  markItemStatus(
                    detailItem.uid,
                    detailItem.status === "dispatched" ? "detected" : "dispatched"
                  )
                }
              >
                {detailItem.status === "dispatched" ? "Quitar Enviada WA" : "Marcar Enviada WA"}
              </button>
              <a
                className="btn btn-secondary"
                href={safeExternalUrl(detailItem.url)}
                target="_blank"
                rel="noopener noreferrer"
              >
                Abrir publicación ↗
              </a>
              <button
                type="button"
                className="btn btn-wa"
                onClick={() => {
                  const target = detailItem;
                  setDetailItem(null);
                  openFicha(target);
                }}
              >
                Preparar Ficha WA
              </button>
            </div>
          </div>
        </div>
      )}

      {briefingOpen && (
        <div className="modal-backdrop" onClick={() => setBriefingOpen(false)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-policia.png"
                  alt="SSP Coahuila"
                  className="modal-head__logo"
                />
                <h2>Corte Ejecutivo de Guardia — WhatsApp</h2>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setBriefingOpen(false)}
              >
                Cerrar
              </button>
            </div>
            <div className="modal-body">
              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Reporte compilado listo para pegar en grupo (editable)</span>
                  <span className="mono">{visibleItems.length} sucesos</span>
                </div>
                <textarea
                  className="textarea mono"
                  rows={14}
                  style={{ fontSize: "0.8rem", lineHeight: 1.5 }}
                  value={briefingText}
                  onChange={(e) => setBriefingText(e.target.value)}
                />
              </div>
              {briefingStatus && (
                <div className="banner" style={{ marginBottom: 0 }}>
                  {briefingStatus}
                </div>
              )}
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-outline"
                onClick={async () => {
                  const clean = stripEmojis(briefingText);
                  await writeTextUniversal(clean);
                  triggerWhatsAppUrl(buildWhatsAppSendUrl(clean, waConfig), waConfig.mode);
                  setBriefingStatus(`Corte copiado y WhatsApp abierto (${waConfig.chatName || waConfig.label})`);
                }}
              >
                Abrir en App Windows ↗
              </button>
              <button
                type="button"
                className="btn btn-wa"
                onClick={async () => {
                  const ok = await writeTextUniversal(stripEmojis(briefingText));
                  setBriefingStatus(
                    ok ? "Corte de guardia copiado al portapapeles" : "Error al copiar corte"
                  );
                }}
              >
                Copiar corte completo
              </button>
            </div>
          </div>
        </div>
      )}

      {waConfigOpen && (
        <div className="modal-backdrop" onClick={() => setWaConfigOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="Policía Cibernética"
                  className="modal-head__logo"
                />
                <h2>Destino WhatsApp — {waConfig.chatName || "CIBERNETICA SSP 2025"}</h2>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setWaConfigOpen(false)}
              >
                Cerrar
              </button>
            </div>
            <div className="modal-body">
              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Aplicación predeterminada al pulsar Enviar</span>
                </div>
                <div className="wa-mode-grid">
                  <button
                    type="button"
                    className={`wa-mode-option ${waConfig.mode === "app" ? "active" : ""}`}
                    onClick={() => updateWaConfigField({ mode: "app" })}
                  >
                    <strong>App Windows (Predeterminado)</strong>
                    <span>Copia foto pura + texto en Win+V y abre directo la app de escritorio WhatsApp (sin navegador web).</span>
                  </button>
                  <button
                    type="button"
                    className={`wa-mode-option ${waConfig.mode === "group" ? "active" : ""}`}
                    onClick={() => updateWaConfigField({ mode: "group" })}
                  >
                    <strong>Grupo Directo en App</strong>
                    <span>Con enlace de invitación abre directo el grupo CIBERNETICA SSP 2025 dentro de la app Windows.</span>
                  </button>
                  <button
                    type="button"
                    className={`wa-mode-option ${waConfig.mode === "web" ? "active" : ""}`}
                    onClick={() => updateWaConfigField({ mode: "web" })}
                  >
                    <strong>WhatsApp Web (Opcional)</strong>
                    <span>Solo si necesitas abrir pestaña en navegador web en lugar de la app de escritorio.</span>
                  </button>
                </div>
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Nombre oficial del chat / grupo</span>
                </div>
                <input
                  type="text"
                  className="input"
                  value={waConfig.chatName || waConfig.label || ""}
                  onChange={(e) =>
                    updateWaConfigField({ chatName: e.target.value, label: e.target.value })
                  }
                  placeholder="CIBERNETICA SSP 2025"
                />
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Enlace de invitación al grupo (opcional — abre el grupo directo en App Windows)</span>
                </div>
                <input
                  type="url"
                  className="input mono"
                  value={waConfig.groupUrl}
                  onChange={(e) => updateWaConfigField({ groupUrl: e.target.value })}
                  placeholder="https://chat.whatsapp.com/..."
                />
              </div>

              <div className="ficha-block">
                <div className="ficha-label">
                  <span>Teléfono directo (opcional, si envías a un contacto específico)</span>
                </div>
                <input
                  type="text"
                  className="input mono"
                  value={waConfig.phone}
                  onChange={(e) => updateWaConfigField({ phone: e.target.value })}
                  placeholder="Ej. 5218441234567 (vacío = grupo CIBERNETICA SSP 2025)"
                />
              </div>
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-wa"
                onClick={saveWaConfigRemote}
              >
                Guardar para toda la red
              </button>
            </div>
          </div>
        </div>
      )}

      {secModalOpen && (
        <div className="modal-backdrop" onClick={() => setSecModalOpen(false)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <strong>Escudo de Ciberseguridad · SIPAC Coahuila</strong>
                <div className="ficha-sub">
                  Controles de defensa en profundidad y registro de eventos bloqueados
                </div>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setSecModalOpen(false)}
              >
                Cerrar
              </button>
            </div>
            <div className="modal-body">
              {secLoading && !secStatus ? (
                <p style={{ margin: 0, color: "var(--color-texto-tenue)" }}>
                  Consultando estado de protecciones...
                </p>
              ) : (
                <>
                  <div className="sec-stats-row">
                    <div className="sec-stat-card">
                      <span className="sec-stat-card__label">Bloqueos (24 h)</span>
                      <strong>{secStatus?.summary?.blocked_24h ?? 0}</strong>
                    </div>
                    <div className="sec-stat-card">
                      <span className="sec-stat-card__label">IPs bloqueadas activas</span>
                      <strong>{secStatus?.banned_ips_count ?? 0}</strong>
                    </div>
                    <div className="sec-stat-card">
                      <span className="sec-stat-card__label">Sesión actual</span>
                      <strong>{secStatus?.is_local_host ? "Equipo Principal" : "Red Local"}</strong>
                    </div>
                    <div className="sec-stat-card">
                      <span className="sec-stat-card__label">Clave de panel</span>
                      <strong>
                        {secStatus?.controls?.access_key_enabled ? "Activa (.env)" : "Opcional"}
                      </strong>
                    </div>
                  </div>

                  <div className="sec-controls-grid">
                    {[
                      ["Anti-Spoofing XFF", secStatus?.controls?.anti_spoof_xff],
                      ["CORS Estricto LAN/VPN", secStatus?.controls?.cors_strict],
                      ["Guardia DNS Rebinding", secStatus?.controls?.dns_rebinding_guard],
                      ["Admin Host-Only", secStatus?.controls?.host_only_admin],
                      ["Rate Limit + Auto-Ban", secStatus?.controls?.rate_limit_active && secStatus?.controls?.auto_ban_active],
                      ["Anti-SSRF Imágenes", secStatus?.controls?.ssrf_guard],
                      ["Anti-Fórmulas CSV", secStatus?.controls?.csv_formula_guard],
                      ["Bloqueo FS Vite + Sin Banner", secStatus?.controls?.vite_fs_lock && secStatus?.controls?.no_server_banner],
                      ["Cabeceras CSP + No-Store", secStatus?.controls?.csp_headers],
                    ].map(([label, active]) => (
                      <div key={label} className={`sec-ctrl-pill ${active ? "ok" : ""}`}>
                        <span className={`scan-dot ${active ? "" : "err"}`} />
                        <span>{label}</span>
                      </div>
                    ))}
                  </div>

                  <div style={{ marginTop: 14 }}>
                    <div className="detail-label" style={{ marginBottom: 6 }}>
                      Bitácora de eventos bloqueados ({secStatus?.events?.length || 0})
                    </div>
                    {!secStatus?.events?.length ? (
                      <div className="sec-empty">
                        Sin intentos maliciosos o bloqueos registrados recientemente.
                      </div>
                    ) : (
                      <div className="sec-events-wrap">
                        <table className="sec-events-table">
                          <thead>
                            <tr>
                              <th>Hora</th>
                              <th>IP</th>
                              <th>Método</th>
                              <th>Ruta</th>
                              <th>Cód.</th>
                              <th>Motivo</th>
                            </tr>
                          </thead>
                          <tbody>
                            {secStatus.events.map((ev) => (
                              <tr key={ev.id}>
                                <td className="mono">{formatDate(ev.ts)}</td>
                                <td className="mono">{ev.ip}</td>
                                <td className="mono">{ev.method}</td>
                                <td className="mono">{ev.path}</td>
                                <td className="mono">{ev.code}</td>
                                <td>{ev.reason}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-outline"
                onClick={openSecurityModal}
              >
                Actualizar bitácora
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => setSecModalOpen(false)}
              >
                Entendido
              </button>
            </div>
          </div>
        </div>
      )}

      {authModalOpen && (
        <div className="modal-backdrop">
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div>
                <strong>Acceso Autorizado · SIPAC Coahuila</strong>
                <div className="ficha-sub">
                  Ingresa la clave institucional definida en PANEL_ACCESS_KEY
                </div>
              </div>
            </div>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const trimmed = authKeyInput.trim();
                if (!trimmed) {
                  setAuthError("Ingresa la clave de acceso.");
                  return;
                }
                setStoredAccessKey(trimmed);
                setAuthError("");
                try {
                  const testRes = await apiFetch("/api/security/status");
                  if (testRes.status === 401) {
                    setStoredAccessKey("");
                    setAuthError("Clave incorrecta; verifica e intenta de nuevo.");
                    return;
                  }
                  setAuthModalOpen(false);
                  setAuthKeyInput("");
                  loadData(false);
                } catch {
                  setAuthError("No se pudo validar contra el servidor.");
                }
              }}
            >
              <div className="modal-body">
                <label className="detail-label" htmlFor="sipac-access-key-input">
                  Clave de Acceso
                </label>
                <input
                  id="sipac-access-key-input"
                  type="password"
                  className="search-input"
                  style={{ width: "100%", marginTop: 6 }}
                  value={authKeyInput}
                  onChange={(e) => setAuthKeyInput(e.target.value)}
                  placeholder="Clave SIPAC..."
                  autoFocus
                />
                {authError && (
                  <p style={{ margin: "8px 0 0", color: "#f87171", fontSize: "0.8rem" }}>
                    {authError}
                  </p>
                )}
              </div>
              <div className="modal-foot">
                <button type="submit" className="btn btn-primary">
                  Desbloquear panel
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {lanModalOpen && (
        <div className="modal-backdrop" onClick={() => setLanModalOpen(false)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="SIPAC Red Local"
                  className="modal-head__logo"
                />
                <h2>Acceso en Red Local — Toda la Oficina y Móviles</h2>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setLanModalOpen(false)}
              >
                Cerrar
              </button>
            </div>
            <div className="modal-body">
              <div className="detail-top-grid">
                <div className="ficha-block lan-qr-box" style={{ margin: 0 }}>
                  <div className="ficha-label" style={{ width: "100%" }}>
                    <span>Código QR para celular / tablet</span>
                    <span className="mono">:5173</span>
                  </div>
                  {(selectedLanUrl || stats.lan_urls?.[0]) && (
                    <img
                      className="lan-qr-img"
                      src={`/api/lan-qr.png?url=${encodeURIComponent(
                        selectedLanUrl || stats.lan_urls[0]
                      )}`}
                      alt="Código QR acceso LAN SIPAC"
                    />
                  )}
                  <span className="mono" style={{ fontSize: "0.78rem", color: "var(--color-texto-suave)" }}>
                    {selectedLanUrl || stats.lan_urls?.[0] || "http://localhost:5173"}
                  </span>
                </div>

                <div className="ficha-block" style={{ margin: 0 }}>
                  <div className="ficha-label">
                    <span>Direcciones activas (0.0.0.0:5173)</span>
                    <span className="mono">Firewall OK</span>
                  </div>
                  <div className="sibling-list">
                    {(stats.lan_endpoints || []).map((ep) => (
                      <div
                        key={ep.url}
                        className={`lan-endpoint-row ${
                          (selectedLanUrl || stats.lan_urls?.[0]) === ep.url ? "active" : ""
                        }`}
                      >
                        <button
                          type="button"
                          className="lan-endpoint-select"
                          onClick={() => setSelectedLanUrl(ep.url)}
                        >
                          <strong>{ep.label}</strong>
                          <span className="mono">{ep.url}</span>
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-compact"
                          onClick={async () => {
                            await writeTextUniversal(ep.url);
                            setNotice(`Dirección de red copiada: ${ep.url}`);
                          }}
                        >
                          Copiar
                        </button>
                      </div>
                    ))}
                  </div>
                  <p style={{ margin: "10px 0 0", fontSize: "0.75rem", color: "var(--color-texto-tenue)", lineHeight: 1.4 }}>
                    Cualquier equipo en la misma red Wi-Fi, Ethernet o Radmin VPN puede abrir SIPAC con estas direcciones sin configuraciones adicionales.
                  </p>
                </div>
              </div>
            </div>
            <div className="modal-foot">
              <button
                type="button"
                className="btn btn-wa"
                onClick={async () => {
                  const target = selectedLanUrl || stats.lan_urls?.[0] || "http://localhost:5173";
                  await writeTextUniversal(target);
                  setNotice(`Dirección principal copiada: ${target}`);
                  setLanModalOpen(false);
                }}
              >
                Copiar enlace principal
              </button>
            </div>
          </div>
        </div>
      )}

      {waToast && (
        <div className="wa-toast" role="status" aria-live="polite">
          <div className="wa-toast__row">
            <img
              className="wa-toast__thumb"
              src={itemMediaUrl(waToast.item.uid)}
              alt=""
            />
            <div className="wa-toast__copy">
              <div className="wa-toast__title">
                {waToast.item.place || "COAHUILA"} · Listo para WhatsApp
              </div>
              <div className="wa-toast__sub">{waToast.msg}</div>
            </div>
            <button
              type="button"
              className="search-box__clear"
              style={{ position: "static" }}
              onClick={() => setWaToast(null)}
              aria-label="Cerrar aviso"
            >
              ×
            </button>
          </div>
          <div className="wa-toast__actions">
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={() => copyImageForWhatsApp(waToast.item)}
            >
              1. Copiar Foto
            </button>
            <button
              type="button"
              className="btn btn-outline btn-compact"
              onClick={() => copyOnlyText(waToast.payload)}
            >
              2. Copiar Texto + Link
            </button>
            <button
              type="button"
              className="btn btn-wa btn-compact"
              onClick={() => sendToWhatsAppWithImage(waToast.item)}
            >
              Abrir Chat Novedad ↗
            </button>
          </div>
        </div>
      )}
    </>
  );
}
