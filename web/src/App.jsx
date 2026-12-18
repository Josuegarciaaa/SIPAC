import { Suspense, lazy, memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import Fuse from "fuse.js";
import { Toaster, toast } from "sonner";
import {
  Activity,
  ArrowUp,
  Bell,
  BellOff,
  Check,
  CheckCheck,
  CheckCircle2,
  ClipboardList,
  Cpu,
  Crosshair,
  ExternalLink,
  Eye,
  FileText,
  HelpCircle,
  History,
  Image as ImageIcon,
  LayoutGrid,
  MapPin,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Pause,
  Pin,
  Play,
  PlusCircle,
  Radio,
  RefreshCw,
  Search,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Table2,
  Trash2,
  Tv,
  UserCheck,
  Users,
  Copy,
  XCircle,
} from "lucide-react";
import {
  FaFacebookF,
  FaGlobe,
  FaHashtag,
  FaInstagram,
  FaRedditAlien,
  FaShareNodes,
  FaTelegram,
  FaTiktok,
  FaWhatsapp,
  FaXTwitter,
  FaYoutube,
} from "react-icons/fa6";
const InteractiveTour = lazy(() => import("./InteractiveTour.jsx"));
const ExpedienteDrawer = lazy(() => import("./ExpedienteDrawer.jsx"));
const VideowallMode = lazy(() => import("./VideowallMode.jsx"));
const CommandPalette = lazy(() => import("./CommandPalette.jsx"));
const AnalyticsCoahuilaModal = lazy(() => import("./AnalyticsCoahuilaModal.jsx"));
const ShiftBriefingModal = lazy(() => import("./ShiftBriefingModal.jsx"));
const AuditLogModal = lazy(() => import("./AuditLogModal.jsx"));

const AXES = ["", "Estatal", "Federal", "Ciberseguridad", "Cibernéticas MX"];
const NOTIF_PROMPT_KEY = "sipac_notif_prompt_ts_v1";
const NOTIF_PROMPT_TTL_MS = 18 * 60 * 60 * 1000;

function shouldShowNotifPrompt() {
  if (typeof window === "undefined" || typeof Notification === "undefined") return false;
  try {
    const ts = Number(localStorage.getItem(NOTIF_PROMPT_KEY) || "0");
    return !ts || Date.now() - ts >= NOTIF_PROMPT_TTL_MS;
  } catch {
    return false;
  }
}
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

const CATEGORY_LABELS = {
  poblacional: "Poblacional",
  ciberseguridad: "Ciberseguridad",
  ciberneticas_mx: "Cibernéticas MX",
};

const MEDIA_LABELS = {
  social: "Redes Sociales",
  facebook: "Facebook",
  instagram: "Instagram",
  x: "X / Twitter",
  tiktok: "TikTok",
  telegram: "Telegram",
  youtube: "YouTube",
  reddit: "Reddit / OSINT",
  web: "Sitios Web",
};

const MEDIA_SHORT = {
  facebook: "FB",
  instagram: "IG",
  x: "X",
  tiktok: "TT",
  telegram: "TG",
  youtube: "YT",
  reddit: "OSINT",
  web: "WEB",
};

const PATROL_HASHTAGS = {
  poblacional: [
    { tag: "#UltimaHora", query: "alerta" },
    { tag: "#AlertaAmber", query: "Alerta Amber" },
    { tag: "#ProtocoloAlba", query: "Protocolo Alba" },
    { tag: "#Detenido", query: "detenido" },
    { tag: "#Balacera", query: "balacera" },
    { tag: "#Robo", query: "robo" },
    { tag: "#Bloqueo", query: "bloqueo" },
    { tag: "#Desaparecido", query: "desaparecido" },
    { tag: "#Huachicol", query: "huachicol" },
    { tag: "#Cateo", query: "cateo" },
    { tag: "#DenunciaCiudadana", query: "denuncia" },
    { tag: "#ReporteVial", query: "choque" },
    { tag: "#SSPCoahuila", query: "SSP Coahuila" },
    { tag: "#FGE", query: "FGE" },
  ],
  coahuila: [
    { tag: "#Saltillo", query: "Saltillo" },
    { tag: "#Torreón", query: "Torreón" },
    { tag: "#Monclova", query: "Monclova" },
    { tag: "#PiedrasNegras", query: "Piedras Negras" },
    { tag: "#Acuña", query: "Acuña" },
    { tag: "#RamosArizpe", query: "Ramos Arizpe" },
    { tag: "#Arteaga", query: "Arteaga" },
    { tag: "#Sabinas", query: "Sabinas" },
    { tag: "#Múzquiz", query: "Múzquiz" },
    { tag: "#Parras", query: "Parras" },
    { tag: "#LaLaguna", query: "Laguna" },
    { tag: "#Frontera", query: "Frontera" },
  ],
  ciberseguridad: [
    { tag: "#Phishing", query: "phishing" },
    { tag: "#Hackeo", query: "hackeo" },
    { tag: "#Filtración", query: "filtración" },
    { tag: "#Ransomware", query: "ransomware" },
    { tag: "#Estafa", query: "estafa" },
    { tag: "#Extorsión", query: "extorsión" },
    { tag: "#Montadeudas", query: "montadeudas" },
    { tag: "#Clonación", query: "clonación" },
    { tag: "#DataBreach", query: "breach" },
    { tag: "#CVE", query: "CVE" },
    { tag: "#ZeroDay", query: "zero-day" },
    { tag: "#BreachForums", query: "BreachForums" },
    { tag: "#AMIDCI", query: "AMIDCI" },
    { tag: "#PoliciaCibernetica", query: "cibernética" },
  ],
  ciberneticas_mx: [
    { tag: "#Chiapas", query: "Chiapas" },
    { tag: "#CDMX", query: "CDMX" },
    { tag: "#EdoMéx", query: "Estado de México" },
    { tag: "#NuevoLeón", query: "Nuevo León" },
    { tag: "#Jalisco", query: "Jalisco" },
    { tag: "#Puebla", query: "Puebla" },
    { tag: "#Tamaulipas", query: "Tamaulipas" },
    { tag: "#Chihuahua", query: "Chihuahua" },
    { tag: "#Sonora", query: "Sonora" },
    { tag: "#Yucatán", query: "Yucatán" },
    { tag: "#QuintanaRoo", query: "Quintana Roo" },
    { tag: "#SLP", query: "San Luis Potosí" },
    { tag: "#Aguascalientes", query: "Aguascalientes" },
    { tag: "#Veracruz", query: "Veracruz" },
    { tag: "#Guanajuato", query: "Guanajuato" },
    { tag: "#CERTMX", query: "CERT-MX" },
  ],
};

function extractPostHashtags(title, summary) {
  const combined = `${title || ""} ${summary || ""}`;
  const matches = combined.match(/#[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9_]{2,27}/g) || [];
  const seen = new Set();
  const out = [];
  for (const raw of matches) {
    const clean = raw.trim();
    const low = clean.toLowerCase();
    if (seen.has(low) || /^#\d+$/.test(low)) continue;
    seen.add(low);
    out.push(clean);
    if (out.length >= 2) break;
  }
  return out;
}

function cleanSourceName(src) {
  return String(src || "").replace(
    /^(?:Facebook|Instagram|Telegram|Reddit|OSINT|4chan|YouTube|Web RSS|X \/ Twitter|X \/ Bluesky|TikTok)\s*—\s*/i,
    ""
  );
}

function inferItemMedia(item) {
  if (item?.media && MEDIA_SHORT[item.media]) return item.media;
  const tags = (item?.tags || []).map((t) => String(t).toLowerCase());
  const src = String(item?.source || "").toLowerCase();
  if (tags.includes("tiktok") || src.startsWith("tiktok")) return "tiktok";
  if (tags.includes("instagram") || src.startsWith("instagram")) return "instagram";
  if (tags.includes("telegram") || tags.includes("tg") || src.startsWith("telegram")) return "telegram";
  if (tags.includes("youtube") || tags.includes("yt") || src.startsWith("youtube")) return "youtube";
  if (tags.includes("x") || tags.includes("twitter") || src.startsWith("x /")) return "x";
  if (tags.includes("facebook") || src.startsWith("facebook")) return "facebook";
  if (
    tags.includes("reddit") ||
    tags.includes("foros") ||
    tags.includes("4chan") ||
    (tags.includes("osint") && !tags.includes("webrss") && !src.startsWith("web rss")) ||
    src.startsWith("reddit") ||
    src.startsWith("osint") ||
    src.startsWith("4chan")
  )
    return "reddit";
  return "web";
}

function MediaIcon({ media, size = 11, badge = true }) {
  const m = MEDIA_SHORT[media] ? media : "web";
  const Icon =
    m === "facebook"
      ? FaFacebookF
      : m === "instagram"
      ? FaInstagram
      : m === "x"
      ? FaXTwitter
      : m === "tiktok"
      ? FaTiktok
      : m === "telegram"
      ? FaTelegram
      : m === "youtube"
      ? FaYoutube
      : m === "reddit"
      ? FaRedditAlien
      : FaGlobe;
  if (!badge) {
    return <Icon size={size} aria-hidden="true" />;
  }
  return (
    <span className={`media-icon media-icon--${m}`} title={MEDIA_LABELS[m] || "Medio"}>
      <Icon size={size} aria-hidden="true" />
    </span>
  );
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
  try {
    const op = (localStorage.getItem("sipac_operator_name") || "").trim();
    if (op && !headers.has("X-Operator")) {
      headers.set("X-Operator", encodeURIComponent(op.slice(0, 40)));
    }
  } catch {
    // ignore storage error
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

function detectSourceUrlPreview(raw) {
  const s = String(raw || "").trim();
  if (!s) return null;
  try {
    const withScheme = /^[a-zA-Z]+:\/\//.test(s) ? s : `https://${s}`;
    const u = new URL(withScheme);
    const host = u.hostname.toLowerCase().replace(/^www\./, "");
    const path = u.pathname || "/";
    if (host.includes("tiktok.com")) {
      const m = path.match(/\/@([A-Za-z0-9._-]+)/);
      return {
        platform: "tiktok",
        label: "TikTok",
        suggestedType: "perfil",
        hint: m ? `Cuenta @${m[1]} · se convertirá a RSSHub TikTok` : "Perfil de TikTok (@cuenta)",
      };
    }
    if (host.includes("facebook.com") || host === "fb.com") {
      if (path.toLowerCase().includes("/groups/")) {
        return {
          platform: "facebook",
          label: "Facebook Grupo",
          suggestedType: "grupo",
          hint: "Grupo público de Facebook · monitoreo vía radar indexado",
        };
      }
      return {
        platform: "facebook",
        label: "Facebook Página",
        suggestedType: "pagina",
        hint: "Página de Facebook · se convertirá a RSSHub Facebook local",
      };
    }
    if (host.includes("instagram.com")) {
      return {
        platform: "instagram",
        label: "Instagram",
        suggestedType: "perfil",
        hint: "Perfil público de Instagram · RSSHub Instagram local",
      };
    }
    if (host === "x.com" || host === "twitter.com") {
      return {
        platform: "x",
        label: "X / Twitter",
        suggestedType: "perfil",
        hint: "Cuenta de X / Twitter · monitoreo directo",
      };
    }
    if (host.includes("youtube.com") || host === "youtu.be") {
      return {
        platform: "youtube",
        label: "YouTube",
        suggestedType: "canal",
        hint: "Canal de YouTube · feed oficial Atom",
      };
    }
    if (host === "t.me" || host.includes("telegram.")) {
      return {
        platform: "telegram",
        label: "Telegram",
        suggestedType: "canal",
        hint: "Canal público de Telegram · RSSHub Telegram local",
      };
    }
    if (host.includes("reddit.com")) {
      return {
        platform: "reddit",
        label: "Reddit",
        suggestedType: "grupo",
        hint: "Comunidad Reddit (.rss nativo)",
      };
    }
    return {
      platform: "web",
      label: "Sitio Web / RSS",
      suggestedType: "sitio",
      hint: `Portal web (${host})`,
    };
  } catch {
    return null;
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
  if (score >= 100) {
    return {
      label: "ALERTA 100",
      tone: "prio-max",
      cls: "prio-badge prio-crit prio-max",
      cardCls: "card--crit card--red-alert",
      rowCls: "row--crit row--red-alert",
    };
  }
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

const LiveClock = memo(function LiveClock() {
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(tick);
  }, []);
  const clock = formatClockParts(nowMs);
  return (
    <time className="cmd-clock mono" title="Hora oficial local de Coahuila">
      <span className="cmd-clock__time">{clock.hora}</span>
      <span className="cmd-clock__date">{clock.fecha}</span>
    </time>
  );
});

function playCriticalChime() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const notes = [783.99, 1046.5];
    notes.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, now + i * 0.11);
      gain.gain.setValueAtTime(0.001, now + i * 0.11);
      gain.gain.exponentialRampToValueAtTime(0.07, now + i * 0.11 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + i * 0.11 + 0.16);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + i * 0.11);
      osc.stop(now + i * 0.11 + 0.17);
    });
    window.setTimeout(() => {
      ctx.close?.().catch?.(() => {});
    }, 500);
  } catch {
    // ignore audio block
  }
}

function playRedAlertSiren() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;
    const pulses = [
      [880, 0.0],
      [1174.66, 0.22],
      [880, 0.44],
      [1174.66, 0.66],
    ];
    pulses.forEach(([freq, offset]) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, now + offset);
      gain.gain.setValueAtTime(0.001, now + offset);
      gain.gain.exponentialRampToValueAtTime(0.14, now + offset + 0.025);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + 0.19);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + offset);
      osc.stop(now + offset + 0.2);
    });
    window.setTimeout(() => {
      ctx.close?.().catch?.(() => {});
    }, 1100);
  } catch {
    // ignore audio block
  }
}

const NewsCard = memo(function NewsCard({
  item,
  idx,
  isFocused,
  isExpanded,
  isCopiedFoto,
  isCopiedTxt,
  activeQueryLower,
  waLabel,
  onOpenDetail,
  onSelectPlace,
  onSelectSource,
  onSelectCategory,
  onSelectAxis,
  onSelectScope,
  onToggleCluster,
  onApplyTopicQuery,
  onToggleReview,
  onTogglePin,
  onOpenFicha,
  onCopyImage,
  onCopyText,
  onSendWa,
}) {
  const prio = priorityInfo(item.score);
  const imgSrc = itemMediaUrl(item.uid);
  const cleanTitle = cleanDisplayTitle(item.title);
  const cleanSummary = extraSummary(cleanTitle, stripEmojis(item.summary));
  const ts = item.published_at || item.published || item.created_at;
  const itemPlace = item.place || "COAHUILA";
  const itemAxis = item.axis || "Estatal";
  const corroCount = item.corroborated_count || 1;
  const siblings = item._collapsed_siblings || [];
  const isDispatched = item.status === "dispatched";
  const isReviewed = item.status === "reviewed";
  const isPinned = Boolean(item.pinned);
  const isFreshNew = (() => {
    if (item.status !== "detected" || !ts) return false;
    const ms = new Date(ts).getTime();
    return Number.isFinite(ms) && Date.now() - ms >= 0 && Date.now() - ms < 25 * 60 * 1000;
  })();
  const itemMedia = inferItemMedia(item);
  const cleanSrc = cleanSourceName(item.source);
  const isTopTarget = (item.criteria || []).some((c) =>
    String(c).toLowerCase().includes("objetivo top")
  );
  const matchedLowerSet = new Set((item.matched || []).map((m) => String(m).toLowerCase()));
  const postHashtags = extractPostHashtags(cleanTitle, cleanSummary).filter(
    (ht) => !matchedLowerSet.has(ht.slice(1).toLowerCase())
  );

  return (
    <article
      data-card-idx={idx}
      className={`card card--pro ${prio.cardCls} ${isDispatched ? "card--dispatched" : ""} ${isReviewed ? "card--reviewed" : ""} ${isPinned ? "card--pinned" : ""} ${isTopTarget ? "card--top-target" : ""} ${isFocused ? "card--focused" : ""}`}
    >
      {imgSrc && (
        <div className="card-media">
          <img
            src={imgSrc}
            alt={cleanTitle}
            loading={idx < 4 ? "eager" : "lazy"}
            decoding="async"
            fetchPriority={idx < 4 ? "high" : "low"}
            onClick={() => onOpenDetail(item)}
            style={{ cursor: "pointer" }}
            onError={(e) => {
              if (!e.currentTarget.dataset.fb && item.image) {
                e.currentTarget.dataset.fb = "1";
                e.currentTarget.src = proxyFallbackUrl(item.image);
              }
            }}
          />
          <div className="card-media__scrim" aria-hidden="true" />
          <button
            type="button"
            className="card-media__open-hint"
            onClick={() => onOpenDetail(item)}
            title="Abrir expediente completo"
          >
            <Eye size={11} aria-hidden="true" />
            <span>Expediente</span>
          </button>
          <button
            type="button"
            className={`score-stamp ${prio.tone}`}
            onClick={() => onOpenDetail(item)}
            title="Ver expediente y desglose multicriterio"
          >
            <span className="score-stamp__lvl">{prio.label}</span>
            <span className="score-stamp__num">{item.score}</span>
          </button>
          {cleanSrc && (
            <button
              type="button"
              className="card-media__source"
              onClick={() => onSelectSource(item.source)}
              title={`Filtrar por ${item.source}`}
            >
              <MediaIcon media={itemMedia} size={10} />
              <span>{cleanSrc}</span>
            </button>
          )}
          {isDispatched && <span className="media-status-badge">ENVIADA</span>}
        </div>
      )}

      <div className="card-body">
        <div className="card-kicker">
          <button
            type="button"
            className="kicker-btn kicker-place"
            onClick={() => onSelectPlace(itemPlace)}
            title={`Filtrar por ${itemPlace}`}
          >
            {itemPlace}
          </button>
          <span className="kicker-sep">·</span>
          {isTopTarget && (
            <>
              <span className="top-guard-badge" title="Objetivo prioritario de Guardia (Mejía, Flores, Comandantes)">
                TOP GUARDIA
              </span>
              <span className="kicker-sep">·</span>
            </>
          )}
          {(item.watch_hits || []).length > 0 && (
            <>
              <span
                className="watch-badge"
                title={`Vigilancia Especial de turno: ${item.watch_hits.join(", ")}`}
              >
                VIGILANCIA
              </span>
              <span className="kicker-sep">·</span>
            </>
          )}
          {itemAxis === "Ciberseguridad" ? (
            <button
              type="button"
              className="kicker-btn kicker-btn--axis kicker-btn--ciber"
              onClick={() => onSelectCategory("ciberseguridad")}
              title="Filtrar categoría Ciberseguridad"
            >
              Ciberseguridad
            </button>
          ) : itemAxis === "Cibernéticas MX" ? (
            <button
              type="button"
              className="kicker-btn kicker-btn--axis kicker-btn--cibermx"
              onClick={() => onSelectCategory("ciberneticas_mx")}
              title="Filtrar categoría Cibernéticas MX"
            >
              Cibernéticas MX
            </button>
          ) : (
            <button
              type="button"
              className={`kicker-btn kicker-btn--axis ${itemAxis === "Federal" ? "kicker-btn--federal" : ""}`}
              onClick={() => onSelectAxis(itemAxis)}
              title={`Filtrar sub-eje ${itemAxis}`}
            >
              {itemAxis}
            </button>
          )}
          {(item.scope === "Masivo" || item.scope === "Colectivo") && (
            <>
              <span className="kicker-sep">·</span>
              <button
                type="button"
                className={`kicker-btn ${item.scope === "Masivo" ? "kicker-btn--masivo" : "kicker-btn--colectivo"}`}
                onClick={() => onSelectScope(item.scope)}
                title={`Filtrar por alcance ${item.scope}`}
              >
                {item.scope}
              </button>
            </>
          )}
          {isPinned && (
            <>
              <span className="kicker-sep">·</span>
              <span className="kicker-pinned" title="Nota fijada en seguimiento de turno">Fijada</span>
            </>
          )}
          {isFreshNew && (
            <>
              <span className="kicker-sep">·</span>
              <span className="kicker-fresh" title="Detectada hace menos de 25 min">NUEVA</span>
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
              onClick={() => (siblings.length > 0 ? onToggleCluster(item.uid) : onOpenDetail(item))}
              title="Suceso confirmado por múltiples medios"
            >
              ×{corroCount} medios
            </button>
          )}
          {item.corroborated_states?.length >= 2 && (
            <span
              className="kicker-states"
              title={`Detectado en: ${item.corroborated_states.join(", ")}`}
            >
              ×{item.corroborated_states.length} estados
            </span>
          )}
        </div>

        <h3 className="card-title">
          <a href={safeExternalUrl(item.url)} target="_blank" rel="noopener noreferrer">
            {cleanTitle}
          </a>
        </h3>

        {item.ai_reason ? (
          <p
            className="card-excerpt"
            onClick={() => onOpenDetail(item)}
            title="Clic para abrir expediente en panel lateral"
          >
            {item.ai_reason}
          </p>
        ) : (
          cleanSummary && (
            <p
              className="card-summary card-summary--clickable"
              onClick={() => onOpenDetail(item)}
              title="Clic para abrir expediente completo"
            >
              {cleanSummary.slice(0, 175)}
            </p>
          )
        )}

        {siblings.length > 0 && (
          <div className="sibling-box">
            <button type="button" className="sibling-toggle" onClick={() => onToggleCluster(item.uid)}>
              <span>
                {isExpanded ? "Ocultar" : "Ver"} otras <strong className="mono">{siblings.length}</strong>{" "}
                {siblings.length === 1 ? "nota" : "notas"} del suceso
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
                    <span>{cleanSourceName(sib.source)}</span>
                    <span className="mono">Score {sib.score} ↗</span>
                  </a>
                ))}
              </div>
            )}
          </div>
        )}

        {((item.matched || []).length > 0 || postHashtags.length > 0) && (
          <div className="meta-foot-tags" aria-label="Temas y hashtags detectados">
            {(item.matched || []).slice(0, 2).map((topic) => (
              <button
                key={topic}
                type="button"
                className={`topic-inline ${activeQueryLower === topic.toLowerCase() ? "active" : ""}`}
                onClick={() => onApplyTopicQuery(topic)}
                title={`Filtrar por "${topic}"`}
              >
                #{topic}
              </button>
            ))}
            {postHashtags.map((ht) => {
              const kw = ht.slice(1);
              return (
                <button
                  key={ht}
                  type="button"
                  className={`topic-inline topic-inline--hash ${
                    activeQueryLower === kw.toLowerCase() ? "active" : ""
                  }`}
                  onClick={() => onApplyTopicQuery(kw)}
                  title={`Buscar hashtag ${ht}`}
                >
                  {ht}
                </button>
              );
            })}
          </div>
        )}
      </div>

      <div className="card-foot">
        <div className="card-foot-left">
          <span className="time-rel" title={formatDate(ts)}>
            {formatRelative(ts)}
          </span>
          {item.handled_by && (
            <span className="card-handled-by" title={`Atendido por: ${item.handled_by}`}>
              Por: {item.handled_by}
            </span>
          )}
        </div>
        <div className="card-foot-actions">
          <button
            type="button"
            className={`btn card-icon-btn ${isPinned ? "is-pinned" : ""}`}
            onClick={() => onTogglePin?.(item.uid, isPinned)}
            title={isPinned ? "Quitar fijado (tecla P)" : "Fijar nota en seguimiento (tecla P)"}
            aria-label={isPinned ? "Desfijar nota" : "Fijar nota"}
          >
            <Pin size={13} aria-hidden="true" />
          </button>
          <button
            type="button"
            className={`btn card-icon-btn ${isReviewed ? "is-reviewed" : ""}`}
            onClick={() => onToggleReview(item.uid, isReviewed)}
            title={isReviewed ? "Revisada (clic para desmarcar)" : "Marcar nota como revisada"}
            aria-label={isReviewed ? "Desmarcar revisada" : "Marcar revisada"}
          >
            <CheckCircle2 size={13} aria-hidden="true" />
          </button>
          <button
            type="button"
            className={`btn card-icon-btn ${isCopiedFoto ? "is-copied" : ""}`}
            onClick={() => onCopyImage(item)}
            title="Copiar fotografía para WhatsApp (Ctrl+V)"
            aria-label="Copiar foto"
          >
            {isCopiedFoto ? <Check size={13} aria-hidden="true" /> : <ImageIcon size={13} aria-hidden="true" />}
          </button>
          <button
            type="button"
            className={`btn card-icon-btn ${isCopiedTxt ? "is-copied" : ""}`}
            onClick={() => onCopyText(item)}
            title="Copiar texto y enlace para WhatsApp"
            aria-label="Copiar texto"
          >
            {isCopiedTxt ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
          </button>
          <button
            type="button"
            className="btn card-icon-btn card-icon-btn--exp"
            onClick={() => onOpenDetail(item)}
            title="Abrir expediente completo (tecla E)"
            aria-label="Abrir expediente"
          >
            <Eye size={13} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn card-icon-btn"
            onClick={() => onOpenFicha(item)}
            title="Preparar ficha editable o descargar PNG"
            aria-label="Abrir ficha"
          >
            <FileText size={13} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn btn-wa btn-compact"
            onClick={() => onSendWa(item)}
            title={`Enviar fotografía + texto a ${waLabel}`}
          >
            <FaWhatsapp size={13} aria-hidden="true" />
            <span>Enviar</span>
          </button>
        </div>
      </div>
    </article>
  );
});

export default function App() {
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
    pinned_count: 0,
    tier_counts: { critico: 0, alto: 0, medio: 0, bajo: 0, minimo: 0 },
    by_category: { poblacional: 0, ciberseguridad: 0, ciberneticas_mx: 0 },
    category_critical: { poblacional: 0, ciberseguridad: 0, ciberneticas_mx: 0 },
    by_media: { all: 0, social: 0, facebook: 0, instagram: 0, x: 0, tiktok: 0, telegram: 0, youtube: 0, reddit: 0, web: 0 },
    by_category_media: {},
    avg_score: 0,
    media_cache_keep_days: 10,
    media_cache_files: 0,
    rsshub: { ok: true, url: "http://localhost:18120" },
    by_source: [],
    active_sources: [],
    by_axis: [],
    by_place: [],
    by_region: [],
    municipalities: ALL_COAHUILA_MUNICIPALITIES,
    top_topics: [],
    top_topics_24h: [],
    hourly_24h: [],
    ai: {
      ok: false,
      configured: false,
      provider: "gemini",
      model: "gemini-3.5-flash-lite",
      provider_statuses: [],
      evaluated_count: 0,
      last_error: "",
    },
    intelligence: {
      hotspots_24h: [],
      national_cyber_campaigns: [],
      urgent_pending: { count: 0, items: [] },
      velocity_2h: { count_2h: 0, baseline_2h: 0, surge: false },
    },
    pending_suggestions_count: 0,
    watch_terms_count: 0,
  });
  const [items, setItems] = useState([]);

  const [category, setCategory] = useState("poblacional"); // "" | "poblacional" | "ciberseguridad"
  const [media, setMedia] = useState(""); // "" | "social" | "facebook" | "instagram" | "x" | "tiktok" | "telegram" | "reddit" | "web"
  const [axis, setAxis] = useState("");
  const [place, setPlace] = useState("");
  const [region, setRegion] = useState("");
  const [source, setSource] = useState("");
  const [sourceQuery, setSourceQuery] = useState("");
  const [sourceChannel, setSourceChannel] = useState("all");
  const [placeQuery, setPlaceQuery] = useState("");
  const [railTab, setRailTab] = useState("patrol");
  const [railCollapsed, setRailCollapsed] = useState(false);
  const [scope, setScope] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [hours, setHours] = useState(0);
  const [onlyMatched, setOnlyMatched] = useState(false);
  const [onlyCorroborated, setOnlyCorroborated] = useState(false);
  const [onlyWatch, setOnlyWatch] = useState(false);
  const [onlyPinned, setOnlyPinned] = useState(false);
  const [hideNoise, setHideNoise] = useState(false);
  const [groupEvents, setGroupEvents] = useState(true);
  const [focusedIdx, setFocusedIdx] = useState(-1);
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
  const [hashtagGroup, setHashtagGroup] = useState("temas"); // "temas" | "coahuila"
  const [minScore, setMinScore] = useState(0);
  const [maxScore, setMaxScore] = useState(100);
  const [sort, setSort] = useState("recent_relevant");

  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [renderLimit, setRenderLimit] = useState(24);
  const [fetchLimit, setFetchLimit] = useState(96);
  const [quickCopiedId, setQuickCopiedId] = useState(null);
  const [expandedClusters, setExpandedClusters] = useState({});
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);
  const hasLoadedRef = useRef(false);
  const prefetchDoneRef = useRef(false);
  const wasScanRunningRef = useRef(false);
  const itemsSigRef = useRef("");
  const itemsClientCacheRef = useRef(new Map());
  const loadMoreRef = useRef(null);
  const requestSeqRef = useRef(0);
  const abortRef = useRef(null);
  const searchInputRef = useRef(null);

  // Modals: WhatsApp Ficha & Expediente Multicriterio
  const [fichaItem, setFichaItem] = useState(null);
  const [fichaText, setFichaText] = useState("");
  const [fichaStatus, setFichaStatus] = useState("");
  const fichaImgRef = useRef(null);
  const [detailItem, setDetailItem] = useState(null);
  const [waConfig, setWaConfig] = useState(() => loadWaConfig());
  const [waConfigOpen, setWaConfigOpen] = useState(false);
  const [configTab, setConfigTab] = useState("whatsapp"); // "whatsapp" | "alerts"
  const [alertCfg, setAlertCfg] = useState(null);
  const [alertForm, setAlertForm] = useState({
    enabled: true,
    notify_score_100: true,
    notify_watch: true,
    telegram_bot_token: "",
    telegram_chat_id: "",
    webhook_url: "",
    webhook_kind: "auto",
  });
  const [alertCfgSaving, setAlertCfgSaving] = useState(false);
  const [alertCfgTesting, setAlertCfgTesting] = useState(false);
  const [alertCfgFeedback, setAlertCfgFeedback] = useState(null);
  const [notifPerm, setNotifPerm] = useState(() =>
    typeof Notification === "undefined" ? "unsupported" : Notification.permission
  );
  const [notifPromptOpen, setNotifPromptOpen] = useState(() => shouldShowNotifPrompt());
  const [secModalOpen, setSecModalOpen] = useState(false);
  const [auditModalOpen, setAuditModalOpen] = useState(false);
  const [operatorName, setOperatorName] = useState(() => {
    try {
      return (localStorage.getItem("sipac_operator_name") || "").trim().slice(0, 40);
    } catch {
      return "";
    }
  });
  const editOperatorName = useCallback(() => {
    const next = window.prompt(
      "Nombre del operador de guardia (se envía en Auditoría y en las notas que atiendas):",
      operatorName
    );
    if (next === null) return;
    const clean = next.trim().slice(0, 40);
    setOperatorName(clean);
    try {
      if (clean) localStorage.setItem("sipac_operator_name", clean);
      else localStorage.removeItem("sipac_operator_name");
    } catch {
      // ignore storage error
    }
    toast.success(clean ? `Operador activo: ${clean}` : "Identidad de operador limpiada");
  }, [operatorName]);
  const [secStatus, setSecStatus] = useState(null);
  const [secLoading, setSecLoading] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authKeyInput, setAuthKeyInput] = useState("");
  const [authError, setAuthError] = useState("");
  const [waToast, setWaToast] = useState(null);
  const waToastTimerRef = useRef(null);

  // Collaborative Suggest Source Modal + Onboarding Tutorial
  const [sourcesModalOpen, setSourcesModalOpen] = useState(false);
  const [sourcesTab, setSourcesTab] = useState("suggest"); // "suggest" | "inbox"
  const [suggestedList, setSuggestedList] = useState([]);
  const [suggestedCounts, setSuggestedCounts] = useState({
    pendiente: 0,
    agregada: 0,
    descartada: 0,
    total: 0,
  });
  const [suggestedIsAdmin, setSuggestedIsAdmin] = useState(false);
  const [suggestedFilter, setSuggestedFilter] = useState("pendiente");
  const [suggestedLoading, setSuggestedLoading] = useState(false);
  const [sugActionBusyId, setSugActionBusyId] = useState(null);
  const [sugSubmitting, setSugSubmitting] = useState(false);
  const [sugFeedback, setSugFeedback] = useState(null); // { type: "ok" | "err", text: string }
  const [sugForm, setSugForm] = useState(() => {
    let savedBy = "";
    try {
      savedBy = localStorage.getItem("sipac_operator_name") || "";
    } catch {
      savedBy = "";
    }
    return {
      url: "",
      name: "",
      source_type: "pagina",
      category: "poblacional",
      municipality: "",
      submitted_by: savedBy,
      notes: "",
    };
  });

  const [tutorialOpen, setTutorialOpen] = useState(() => {
    try {
      return localStorage.getItem("sipac_tutorial_v2_done") !== "1";
    } catch {
      return false;
    }
  });
  const [tutorialStep, setTutorialStep] = useState(0);
  const [tutorialSkipNext, setTutorialSkipNext] = useState(true);

  const [critAlertsEnabled, setCritAlertsEnabled] = useState(() => {
    try {
      return localStorage.getItem("sipac_crit_alerts_enabled") === "1";
    } catch {
      return false;
    }
  });
  const [critAlertMin, setCritAlertMin] = useState(() => {
    try {
      const saved = Number(localStorage.getItem("sipac_crit_alert_min"));
      return [85, 92, 100].includes(saved) ? saved : 92;
    } catch {
      return 92;
    }
  });
  const [sseConnected, setSseConnected] = useState(false);
  const sseDebounceRef = useRef(null);
  const cycleCritAlertMin = useCallback(() => {
    setCritAlertMin((prev) => {
      const next = prev === 92 ? 100 : prev === 100 ? 85 : 92;
      try {
        localStorage.setItem("sipac_crit_alert_min", String(next));
      } catch {
        // ignore storage error
      }
      toast.success(`Umbral de alerta sonora/escritorio: ${next === 100 ? "Solo Alerta 100" : `${next}+`}`);
      return next;
    });
  }, []);
  const seenCritUidsRef = useRef(new Set());
  const critSeededRef = useRef(false);
  const seenRedAlertUidsRef = useRef(new Set());
  const redSeededRef = useRef(false);
  const [ackedRedAlertUids, setAckedRedAlertUids] = useState(() => {
    try {
      const raw = sessionStorage.getItem("sipac_acked_red_alerts");
      return raw ? JSON.parse(raw) : [];
    } catch {
      return [];
    }
  });
  const ackRedAlert = useCallback((uid) => {
    if (!uid) return;
    setAckedRedAlertUids((prev) => {
      if (prev.includes(uid)) return prev;
      const next = [...prev.slice(-49), uid];
      try {
        sessionStorage.setItem("sipac_acked_red_alerts", JSON.stringify(next));
      } catch {
        // ignore storage error
      }
      return next;
    });
  }, []);
  const [videowallOpen, setVideowallOpen] = useState(false);
  const [briefingModalOpen, setBriefingModalOpen] = useState(false);
  const [pendingNewCount, setPendingNewCount] = useState(0);
  const [isScrolledDown, setIsScrolledDown] = useState(false);
  const seenFeedUidsRef = useRef(new Set());
  const lastFilterKeyRef = useRef("");
  const [cmdPaletteOpen, setCmdPaletteOpen] = useState(false);
  const [analyticsModalOpen, setAnalyticsModalOpen] = useState(false);
  const railSourcesParentRef = useRef(null);
  const healthListParentRef = useRef(null);

  const [watchModalOpen, setWatchModalOpen] = useState(false);
  const [watchTerms, setWatchTerms] = useState([]);
  const [watchLoading, setWatchLoading] = useState(false);
  const [watchInput, setWatchInput] = useState("");
  const [watchNotesInput, setWatchNotesInput] = useState("");
  const [watchSubmitting, setWatchSubmitting] = useState(false);
  const [watchFeedback, setWatchFeedback] = useState(null);

  const [healthData, setHealthData] = useState(null);
  const [healthLoading, setHealthLoading] = useState(false);
  const [healthStatusFilter, setHealthStatusFilter] = useState("all");
  const [healthChannelFilter, setHealthChannelFilter] = useState("all");
  const [healthQuery, setHealthQuery] = useState("");
  const [healthProbingName, setHealthProbingName] = useState("");
  const [healthDisabling, setHealthDisabling] = useState("");
  const [healthFeedback, setHealthFeedback] = useState(null);

  const changeLayoutMode = useCallback((nextMode) => {
    setLayoutMode(nextMode);
    try {
      localStorage.setItem("sipac_layout_mode", nextMode);
    } catch {
      // ignore storage errors
    }
  }, []);

  const selectCategory = useCallback((nextCat) => {
    setCategory(nextCat);
    setAxis((prevAxis) =>
      nextCat === "ciberseguridad" ||
      nextCat === "ciberneticas_mx" ||
      prevAxis === "Ciberseguridad" ||
      prevAxis === "Cibernéticas MX"
        ? ""
        : prevAxis
    );
    if (nextCat === "ciberneticas_mx") {
      setPlace("");
      setRegion("");
    }
  }, []);

  const toggleTema = useCallback(() => {
    setTema((prev) => {
      const next = prev === "oscuro" ? "claro" : "oscuro";
      document.documentElement.setAttribute("data-tema", next);
      localStorage.setItem("sipac_modo", next);
      const meta = document.querySelector('meta[name="theme-color"]');
      if (meta) {
        meta.setAttribute("content", next === "claro" ? "#0a192c" : "#080c14");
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
    }, 140);
    return () => clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    setFetchLimit(96);
  }, [category, media, q]);

  const loadData = useCallback(async (silent = false, opts = {}) => {
    const includeStats = opts.includeStats !== undefined ? Boolean(opts.includeStats) : true;
    const seq = ++requestSeqRef.current;
    if (abortRef.current) {
      abortRef.current.abort();
    }
    const controller = new AbortController();
    abortRef.current = controller;

    const activeLimit = layoutMode === "table" ? Math.max(fetchLimit, 180) : fetchLimit;
    const params = new URLSearchParams({
      limit: String(activeLimit),
      min_score: String(minScore),
      max_score: String(maxScore),
      has_image: "true",
      sort,
    });
    if (category) params.set("category", category);
    if (media) params.set("media", media);
    if (axis) params.set("axis", axis);
    if (place) params.set("place", place);
    else if (region) params.set("region", region);
    if (source) params.set("source", source);
    if (scope) params.set("scope", scope);
    if (statusFilter) params.set("status", statusFilter);
    if (hours > 0) params.set("hours", String(hours));
    if (onlyMatched) params.set("only_matched", "true");
    if (onlyCorroborated) params.set("only_corroborated", "true");
    if (onlyWatch) params.set("only_watch", "true");
    if (onlyPinned) params.set("only_pinned", "true");
    if (hideNoise) params.set("hide_noise", "true");
    if (q.trim()) params.set("q", q.trim());

    const filterSig = [
      category,
      media,
      axis,
      place,
      region,
      source,
      scope,
      statusFilter,
      hours,
      onlyMatched,
      onlyCorroborated,
      onlyWatch,
      onlyPinned,
      hideNoise,
      q.trim(),
      minScore,
      maxScore,
      sort,
    ].join("|");
    if (lastFilterKeyRef.current !== filterSig) {
      lastFilterKeyRef.current = filterSig;
      seenFeedUidsRef.current = new Set();
      setPendingNewCount(0);
    }

    const cacheKey = params.toString();
    const cachedHit = !silent ? itemsClientCacheRef.current.get(cacheKey) : null;
    if (cachedHit && Date.now() - cachedHit.ts < 15000) {
      setItems(cachedHit.items);
      itemsSigRef.current = cachedHit.sig;
      setLoading(false);
      setRefreshing(true);
    } else if (!silent) {
      if (!hasLoadedRef.current) {
        setLoading(true);
      } else {
        setRefreshing(true);
      }
    }
    setError(null);
    try {
      const needStats = includeStats || !hasLoadedRef.current;
      const [statsRes, itemsRes] = await Promise.all([
        needStats ? apiFetch("/api/stats", { signal: controller.signal }) : Promise.resolve(null),
        apiFetch(`/api/items?${cacheKey}`, { signal: controller.signal }),
      ]);

      if ((statsRes && statsRes.status === 401) || itemsRes.status === 401) {
        setAuthModalOpen(true);
        throw new Error("Acceso protegido con clave de seguridad");
      }
      if ((statsRes && !statsRes.ok) || !itemsRes.ok) {
        throw new Error("No se pudo conectar con la API local");
      }

      const [statsJson, itemsJson] = await Promise.all([
        statsRes ? statsRes.json() : Promise.resolve(null),
        itemsRes.json(),
      ]);
      if (seq !== requestSeqRef.current) return;

      hasLoadedRef.current = true;
      if (statsJson) {
        setStats(statsJson);
        if (statsJson.wa_config && !localStorage.getItem("sipac_wa_cfg_v2")) {
          setWaConfig(statsJson.wa_config);
        }
      }
      const nextItems = itemsJson.items || [];
      if (silent && seenFeedUidsRef.current.size > 0) {
        const newlyArrived = nextItems.filter((it) => it?.uid && !seenFeedUidsRef.current.has(it.uid));
        if (newlyArrived.length > 0 && typeof window !== "undefined" && window.scrollY > 240) {
          setPendingNewCount((prev) => prev + newlyArrived.length);
        }
      }
      nextItems.forEach((it) => {
        if (it?.uid) seenFeedUidsRef.current.add(it.uid);
      });
      const sig = `${nextItems.length}:${nextItems
        .slice(0, 14)
        .map((x) => `${x.uid}-${x.score}-${x.status}-${x.pinned ? 1 : 0}-${x.ai_evaluated ? 1 : 0}`)
        .join("|")}`;
      if (itemsClientCacheRef.current.size >= 24) {
        const oldestKey = itemsClientCacheRef.current.keys().next().value;
        itemsClientCacheRef.current.delete(oldestKey);
      }
      itemsClientCacheRef.current.set(cacheKey, { ts: Date.now(), items: nextItems, sig });
      if (!silent || sig !== itemsSigRef.current) {
        itemsSigRef.current = sig;
        setItems(nextItems);
        setFocusedIdx(-1);
      }

      const incomingRed = [];
      const redSeenMap = new Set();
      [
        ...((statsJson?.intelligence?.red_alerts?.items) || []),
        ...nextItems.filter(
          (it) => (it.score || 0) >= 100 && it.status !== "dispatched" && it.status !== "dismissed"
        ),
      ].forEach((it) => {
        if (!it || !it.uid || redSeenMap.has(it.uid)) return;
        redSeenMap.add(it.uid);
        incomingRed.push(it);
      });
      if (!redSeededRef.current) {
        incomingRed.forEach((it) => seenRedAlertUidsRef.current.add(it.uid));
        redSeededRef.current = true;
      } else {
        const brandNewRed = incomingRed.filter((it) => !seenRedAlertUidsRef.current.has(it.uid));
        incomingRed.forEach((it) => seenRedAlertUidsRef.current.add(it.uid));
        if (brandNewRed.length > 0) {
          const topRed = brandNewRed[0];
          playRedAlertSiren();
          const redBody = `${topRed.place || "COAHUILA"}: ${stripEmojis(topRed.title)}`;
          setNotice(`ALERTA INMEDIATA SCORE 100 — ${redBody.slice(0, 95)}`);
          if (typeof Notification !== "undefined" && Notification.permission === "granted") {
            try {
              const notif = new Notification("🚨 ALERTA INMEDIATA 100 · TIROTEO / EVENTO ARMADO", {
                body: redBody.slice(0, 150),
                icon: "/img/logo-cibernetica.png",
                tag: `sipac-red-${topRed.uid}`,
                requireInteraction: true,
              });
              notif.onclick = () => {
                window.focus?.();
                setDetailItem(nextItems.find((x) => x.uid === topRed.uid) || topRed);
                notif.close();
              };
            } catch {
              // ignore notification error
            }
          }
        }
      }

      const critHits = nextItems.filter(
        (it) => (it.score || 0) >= critAlertMin || (it.watch_hits || []).length > 0
      );
      if (!critSeededRef.current) {
        critHits.forEach((it) => seenCritUidsRef.current.add(it.uid));
        critSeededRef.current = true;
      } else if (critAlertsEnabled) {
        const brandNew = critHits.filter((it) => !seenCritUidsRef.current.has(it.uid));
        critHits.forEach((it) => seenCritUidsRef.current.add(it.uid));
        if (brandNew.length > 0) {
          playCriticalChime();
          const topHit = brandNew[0];
          const isWatch = (topHit.watch_hits || []).length > 0;
          const prefix = isWatch
            ? `VIGILANCIA (${topHit.watch_hits[0]})`
            : `CRÍTICO · ${topHit.score}`;
          const msgBody = `${topHit.place || "COAHUILA"}: ${stripEmojis(topHit.title)}`;
          setNotice(`${prefix} — ${msgBody.slice(0, 90)}`);
          if (typeof Notification !== "undefined" && Notification.permission === "granted") {
            try {
              const notif = new Notification(`SIPAC Coahuila · ${prefix}`, {
                body: msgBody.slice(0, 140),
                icon: "/img/logo-cibernetica.png",
                tag: `sipac-crit-${topHit.uid}`,
              });
              notif.onclick = () => {
                window.focus?.();
                setDetailItem(topHit);
                notif.close();
              };
            } catch {
              // ignore notification error
            }
          }
        }
      } else {
        critHits.forEach((it) => seenCritUidsRef.current.add(it.uid));
      }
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
  }, [axis, category, critAlertMin, critAlertsEnabled, fetchLimit, hideNoise, hours, layoutMode, maxScore, media, minScore, onlyCorroborated, onlyMatched, onlyPinned, onlyWatch, place, q, region, scope, sort, source, statusFilter]);

  useEffect(() => {
    if (loading || !hasLoadedRef.current || prefetchDoneRef.current) return undefined;
    prefetchDoneRef.current = true;
    const timer = setTimeout(() => {
      const targets = [
        { category: "ciberseguridad", media: "" },
        { category: "poblacional", media: "facebook" },
      ];
      targets.forEach(async (t) => {
        const p = new URLSearchParams({
          limit: "96",
          min_score: "0",
          max_score: "100",
          has_image: "true",
          sort: "recent_relevant",
          category: t.category,
        });
        if (t.media) p.set("media", t.media);
        const key = p.toString();
        if (itemsClientCacheRef.current.has(key)) return;
        try {
          const r = await apiFetch(`/api/items?${key}`);
          if (!r.ok) return;
          const j = await r.json();
          const list = j.items || [];
          const sig = `${list.length}:${list
            .slice(0, 14)
            .map((x) => `${x.uid}-${x.score}-${x.status}-${x.ai_evaluated ? 1 : 0}`)
            .join("|")}`;
          itemsClientCacheRef.current.set(key, { ts: Date.now(), items: list, sig });
        } catch {
          // ignore silent background prefetch errors
        }
      });
    }, 900);
    return () => clearTimeout(timer);
  }, [loading]);

  useEffect(() => {
    setRenderLimit(24);
    loadData(false, { includeStats: !hasLoadedRef.current });
    return () => {
      if (abortRef.current) {
        abortRef.current.abort();
      }
    };
  }, [loadData]);

  useEffect(() => {
    if (typeof EventSource === "undefined") return undefined;
    let es;
    let closed = false;
    const connect = () => {
      if (closed) return;
      es = new EventSource("/api/stream");
      es.onopen = () => setSseConnected(true);
      es.addEventListener("sipac", (ev) => {
        setSseConnected(true);
        try {
          const payload = JSON.parse(ev.data || "{}");
          if (payload.type === "connected") return;
        } catch {
          // trigger refresh on malformed payload too
        }
        if (typeof document !== "undefined" && document.hidden) return;
        if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
        sseDebounceRef.current = setTimeout(() => {
          itemsClientCacheRef.current.clear();
          loadData(true, { includeStats: true });
        }, 650);
      });
      es.onerror = () => {
        setSseConnected(false);
      };
    };
    connect();
    return () => {
      closed = true;
      setSseConnected(false);
      if (sseDebounceRef.current) clearTimeout(sseDebounceRef.current);
      if (es) es.close();
    };
  }, [loadData]);

  useEffect(() => {
    const isLiveScanning = Boolean(scanning || stats.auto_scan?.running);
    const intervalMs = sseConnected ? (isLiveScanning ? 12000 : 45000) : isLiveScanning ? 6000 : 12000;
    const id = setInterval(() => {
      if (typeof document === "undefined" || !document.hidden) {
        loadData(true);
      }
    }, intervalMs);
    const onVisibility = () => {
      if (typeof document !== "undefined" && !document.hidden) {
        loadData(true);
      }
    };
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onVisibility);
    }
    return () => {
      clearInterval(id);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onVisibility);
      }
    };
  }, [loadData, scanning, sseConnected, stats.auto_scan?.running]);

  useEffect(() => {
    const runningNow = Boolean(stats.auto_scan?.running);
    if (wasScanRunningRef.current && !runningNow && scanning) {
      setScanning(false);
      itemsClientCacheRef.current.clear();
      const res = stats.auto_scan?.last_result;
      if (res) {
        const purgedMsg = res.media_pruned
          ? ` · ${res.media_pruned} imágenes expiradas purgadas`
          : "";
        setNotice(
          `Análisis completado: ${res.collected} publicaciones revisadas, ${res.saved} guardadas con evidencia${purgedMsg}.`
        );
      }
    }
    wasScanRunningRef.current = runningNow;
  }, [scanning, stats.auto_scan?.last_result, stats.auto_scan?.running]);

  useEffect(() => {
    const onAuthRequired = () => setAuthModalOpen(true);
    window.addEventListener("sipac:auth-required", onAuthRequired);
    return () => window.removeEventListener("sipac:auth-required", onAuthRequired);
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

  const loadSuggestedSources = useCallback(async (statusVal = suggestedFilter) => {
    setSuggestedLoading(true);
    try {
      const qs = statusVal ? `?status=${encodeURIComponent(statusVal)}` : "";
      const res = await apiFetch(`/api/suggested-sources${qs}`);
      if (res.ok) {
        const data = await res.json();
        setSuggestedList(data.items || []);
        setSuggestedCounts(
          data.counts || { pendiente: 0, agregada: 0, descartada: 0, total: 0 }
        );
        setSuggestedIsAdmin(Boolean(data.is_admin));
      }
    } catch {
      // ignore network errors
    } finally {
      setSuggestedLoading(false);
    }
  }, [suggestedFilter]);

  const loadSourceHealth = useCallback(async () => {
    setHealthLoading(true);
    try {
      const res = await apiFetch("/api/sources/health");
      if (res.ok) {
        const data = await res.json();
        setHealthData(data);
      }
    } catch {
      // ignore network error
    } finally {
      setHealthLoading(false);
    }
  }, []);

  const handleProbeSource = useCallback(async (sourceName) => {
    setHealthProbingName(sourceName);
    setHealthFeedback(null);
    try {
      const res = await apiFetch("/api/sources/health/probe", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_name: sourceName }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo probar la fuente");
      }
      setHealthFeedback({
        type: data.ok ? "ok" : "err",
        text: data.ok
          ? `${sourceName}: respondió OK (${data.items_count} notas en feed).`
          : `${sourceName}: error ${data.error || data.status}.`,
      });
      await loadSourceHealth();
    } catch (err) {
      setHealthFeedback({ type: "err", text: err.message || "Error probando fuente" });
    } finally {
      setHealthProbingName("");
    }
  }, [loadSourceHealth]);

  const handleDisableSources = useCallback(async ({ sourceName = "", minConsecutiveErrors = 0 }) => {
    setHealthDisabling(sourceName || "bulk");
    setHealthFeedback(null);
    try {
      const res = await apiFetch("/api/sources/health/disable", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source_name: sourceName,
          min_consecutive_errors: minConsecutiveErrors,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudieron desactivar las fuentes");
      }
      itemsClientCacheRef.current.clear();
      setHealthFeedback({
        type: "ok",
        text:
          data.disabled_count > 0
            ? `Depuración aplicada: ${data.disabled_count} ${data.disabled_count === 1 ? "fuente desactivada" : "fuentes desactivadas"} en config.yaml.`
            : "No había fuentes elegibles pendientes de desactivar.",
      });
      await Promise.all([loadSourceHealth(), loadData(true)]);
    } catch (err) {
      setHealthFeedback({ type: "err", text: err.message || "Error desactivando fuentes" });
    } finally {
      setHealthDisabling("");
    }
  }, [loadData, loadSourceHealth]);

  const openSourcesModal = useCallback((initialTab = "suggest") => {
    setSourcesTab(initialTab);
    setSugFeedback(null);
    setHealthFeedback(null);
    setSourcesModalOpen(true);
    loadSuggestedSources(suggestedFilter);
    if (initialTab === "health") {
      loadSourceHealth();
    }
  }, [loadSourceHealth, loadSuggestedSources, suggestedFilter]);

  const loadAlertChannels = useCallback(async () => {
    try {
      const res = await apiFetch("/api/alert-channels");
      if (res.ok) {
        const data = await res.json();
        setAlertCfg(data);
        setAlertForm((prev) => ({
          ...prev,
          enabled: data.enabled !== false,
          notify_score_100: data.notify_score_100 !== false,
          notify_watch: data.notify_watch !== false,
          telegram_chat_id: data.telegram_chat_id || prev.telegram_chat_id || "",
          webhook_kind: data.webhook_kind || "auto",
        }));
      }
    } catch {
      // ignore network error
    }
  }, []);

  const openConfigModal = useCallback((initialTab = "whatsapp") => {
    setConfigTab(initialTab);
    setAlertCfgFeedback(null);
    setWaConfigOpen(true);
    loadAlertChannels();
  }, [loadAlertChannels]);

  const saveAlertChannelsConfig = useCallback(async (opts = {}) => {
    setAlertCfgSaving(true);
    setAlertCfgFeedback(null);
    try {
      const res = await apiFetch("/api/alert-channels", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: Boolean(alertForm.enabled),
          notify_score_100: Boolean(alertForm.notify_score_100),
          notify_watch: Boolean(alertForm.notify_watch),
          telegram_bot_token: opts.clear_telegram ? "" : alertForm.telegram_bot_token.trim(),
          telegram_chat_id: opts.clear_telegram ? "" : alertForm.telegram_chat_id.trim(),
          webhook_url: opts.clear_webhook ? "" : alertForm.webhook_url.trim(),
          webhook_kind: alertForm.webhook_kind || "auto",
          clear_telegram: Boolean(opts.clear_telegram),
          clear_webhook: Boolean(opts.clear_webhook),
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo guardar la configuración");
      }
      setAlertCfg(data);
      setAlertForm((prev) => ({
        ...prev,
        telegram_bot_token: "",
        webhook_url: "",
        telegram_chat_id: opts.clear_telegram ? "" : data.telegram_chat_id || prev.telegram_chat_id,
      }));
      setAlertCfgFeedback({
        type: "ok",
        text: opts.clear_telegram
          ? "Bot de Telegram eliminado."
          : opts.clear_webhook
          ? "Webhook eliminado."
          : "Canales de alerta externa guardados correctamente.",
      });
    } catch (err) {
      setAlertCfgFeedback({ type: "err", text: err.message || "Error guardando canales" });
    } finally {
      setAlertCfgSaving(false);
    }
  }, [alertForm]);

  const testAlertChannelsConfig = useCallback(async () => {
    setAlertCfgTesting(true);
    setAlertCfgFeedback(null);
    try {
      const res = await apiFetch("/api/alert-channels/test", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "Error enviando prueba");
      }
      const summaryTxt = (data.results || [])
        .map((r) => `${r.channel}: ${r.ok ? "OK" : `Error (${r.detail})`}`)
        .join(" · ");
      setAlertCfgFeedback({
        type: data.ok ? "ok" : "err",
        text: summaryTxt || "Prueba finalizada.",
      });
    } catch (err) {
      setAlertCfgFeedback({ type: "err", text: err.message || "No se pudo enviar la prueba" });
    } finally {
      setAlertCfgTesting(false);
    }
  }, []);

  const markNotifPromptAcked18h = useCallback(() => {
    try {
      localStorage.setItem(NOTIF_PROMPT_KEY, String(Date.now()));
    } catch {
      // ignore storage error
    }
    setNotifPromptOpen(false);
  }, []);

  const requestDesktopNotifications = useCallback(async () => {
    if (typeof Notification === "undefined") {
      setNotifPerm("unsupported");
      markNotifPromptAcked18h();
      return;
    }
    let perm = Notification.permission;
    if (perm === "default") {
      try {
        perm = await Notification.requestPermission();
      } catch {
        perm = Notification.permission;
      }
    }
    setNotifPerm(perm);
    markNotifPromptAcked18h();
    if (perm === "granted") {
      setCritAlertsEnabled(true);
      try {
        localStorage.setItem("sipac_crit_alerts_enabled", "1");
      } catch {
        // ignore
      }
      playCriticalChime();
      setNotice("Notificaciones diarias activadas.");
      try {
        new Notification("SIPAC Coahuila · Notificaciones diarias activas", {
          body: "Alertas críticas y de vigilancia activas.",
          icon: "/img/logo-cibernetica.png",
          tag: "sipac-notif-ready",
        });
      } catch {
        // ignore
      }
    } else if (perm === "denied") {
      setNotice("El navegador tiene bloqueadas las notificaciones; habilítalas en el candado junto a la URL.");
    }
  }, [markNotifPromptAcked18h]);

  const toggleCritAlerts = useCallback(async () => {
    if (!critAlertsEnabled) {
      if (typeof Notification !== "undefined" && Notification.permission === "default") {
        try {
          await Notification.requestPermission();
        } catch {
          // ignore
        }
      }
      playCriticalChime();
      setCritAlertsEnabled(true);
      try {
        localStorage.setItem("sipac_crit_alerts_enabled", "1");
      } catch {
        // ignore
      }
      setNotice("Alertas discretas activadas (sonido + escritorio solo para Críticas 85+ y Vigilancia).");
    } else {
      setCritAlertsEnabled(false);
      try {
        localStorage.setItem("sipac_crit_alerts_enabled", "0");
      } catch {
        // ignore
      }
      setNotice("Alertas de escritorio y sonido desactivadas.");
    }
  }, [critAlertsEnabled]);

  const loadWatchTerms = useCallback(async () => {
    setWatchLoading(true);
    try {
      const res = await apiFetch("/api/watch-terms");
      if (res.ok) {
        const data = await res.json();
        setWatchTerms(data.items || []);
      }
    } catch {
      // ignore
    } finally {
      setWatchLoading(false);
    }
  }, []);

  const openWatchModal = useCallback(() => {
    setWatchFeedback(null);
    setWatchModalOpen(true);
    loadWatchTerms();
  }, [loadWatchTerms]);

  const handleWatchSubmit = useCallback(async (e) => {
    e.preventDefault();
    if (!watchInput.trim()) return;
    setWatchSubmitting(true);
    setWatchFeedback(null);
    try {
      const res = await apiFetch("/api/watch-terms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          term: watchInput.trim(),
          notes: watchNotesInput.trim(),
          created_by: sugForm.submitted_by || "",
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "No se pudo guardar objetivo");
      setWatchInput("");
      setWatchNotesInput("");
      setWatchFeedback({ type: "ok", text: `Objetivo "${data.item?.term}" activado en Vigilancia Especial.` });
      await loadWatchTerms();
      loadData(true);
    } catch (err) {
      setWatchFeedback({ type: "err", text: err.message || "Error guardando objetivo" });
    } finally {
      setWatchSubmitting(false);
    }
  }, [loadData, loadWatchTerms, sugForm.submitted_by, watchInput, watchNotesInput]);

  const handleWatchToggle = useCallback(async (termId) => {
    try {
      const res = await apiFetch(`/api/watch-terms/${termId}/toggle`, { method: "POST" });
      if (res.ok) {
        await loadWatchTerms();
        loadData(true);
      }
    } catch {
      // ignore
    }
  }, [loadData, loadWatchTerms]);

  const handleWatchDelete = useCallback(async (termId) => {
    try {
      const res = await apiFetch(`/api/watch-terms/${termId}/delete`, { method: "POST" });
      if (res.ok) {
        await loadWatchTerms();
        loadData(true);
      }
    } catch {
      // ignore
    }
  }, [loadData, loadWatchTerms]);

  const handleSugUrlChange = useCallback((nextUrl) => {
    const preview = detectSourceUrlPreview(nextUrl);
    setSugForm((prev) => ({
      ...prev,
      url: nextUrl,
      source_type: preview ? preview.suggestedType : prev.source_type,
    }));
  }, []);

  const handleSugSubmit = useCallback(async (e) => {
    e.preventDefault();
    if (!sugForm.url.trim()) {
      setSugFeedback({ type: "err", text: "Pega primero el enlace de la página, grupo o perfil." });
      return;
    }
    setSugSubmitting(true);
    setSugFeedback(null);
    try {
      if (sugForm.submitted_by.trim()) {
        try {
          localStorage.setItem("sipac_operator_name", sugForm.submitted_by.trim());
        } catch {
          // ignore
        }
      }
      const res = await apiFetch("/api/suggested-sources", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(sugForm),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo guardar la propuesta");
      }
      setSugFeedback({
        type: "ok",
        text: `Guardado en buzón: ${data.item?.name || "Fuente"}. Queda lista para revisión.`,
      });
      setSugForm((prev) => ({ ...prev, url: "", name: "", notes: "" }));
      setStats((prev) => ({
        ...prev,
        pending_suggestions_count: (prev.pending_suggestions_count || 0) + 1,
      }));
      await loadSuggestedSources(suggestedFilter);
    } catch (err) {
      setSugFeedback({ type: "err", text: err.message || "Error al guardar fuente" });
    } finally {
      setSugSubmitting(false);
    }
  }, [loadSuggestedSources, sugForm, suggestedFilter]);

  const handleSugApprove = useCallback(async (item) => {
    setSugActionBusyId(item.id);
    setSugFeedback(null);
    try {
      const res = await apiFetch(`/api/suggested-sources/${item.id}/approve`, {
        method: "POST",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo integrar la fuente");
      }
      setSugFeedback({ type: "ok", text: data.message || "Fuente integrada a SIPAC." });
      setNotice(data.message || "Fuente integrada a SIPAC.");
      await loadSuggestedSources(suggestedFilter);
    } catch (err) {
      setSugFeedback({ type: "err", text: err.message || "Error al integrar fuente" });
    } finally {
      setSugActionBusyId(null);
    }
  }, [loadSuggestedSources, suggestedFilter]);

  const handleSugStatus = useCallback(async (item, nextStatus) => {
    setSugActionBusyId(item.id);
    setSugFeedback(null);
    try {
      const res = await apiFetch(`/api/suggested-sources/${item.id}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data.detail || "No se pudo actualizar estado");
      }
      await loadSuggestedSources(suggestedFilter);
    } catch (err) {
      setSugFeedback({ type: "err", text: err.message || "Error al actualizar estado" });
    } finally {
      setSugActionBusyId(null);
    }
  }, [loadSuggestedSources, suggestedFilter]);

  const handleSugDelete = useCallback(async (item) => {
    setSugActionBusyId(item.id);
    setSugFeedback(null);
    try {
      const res = await apiFetch(`/api/suggested-sources/${item.id}/delete`, {
        method: "POST",
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail || "No se pudo eliminar");
      }
      await loadSuggestedSources(suggestedFilter);
    } catch (err) {
      setSugFeedback({ type: "err", text: err.message || "Error al eliminar propuesta" });
    } finally {
      setSugActionBusyId(null);
    }
  }, [loadSuggestedSources, suggestedFilter]);

  const closeTutorial = useCallback((persistChoice = tutorialSkipNext) => {
    if (persistChoice) {
      try {
        localStorage.setItem("sipac_tutorial_v2_done", "1");
      } catch {
        // ignore
      }
    }
    setTutorialOpen(false);
  }, [tutorialSkipNext]);

  const openTutorialModal = useCallback(() => {
    setTutorialStep(0);
    setTutorialOpen(true);
  }, []);

  const handleTourBeforeStep = useCallback((step) => {
    if (step?.ensureRailOpen) {
      setRailCollapsed(false);
    }
    if (step?.ensureCardsLayout) {
      setLayoutMode("cards");
    }
  }, []);

  const handleTourDemoAction = useCallback((action) => {
    if (action === "toggle-cibermx") {
      selectCategory(category === "ciberneticas_mx" ? "poblacional" : "ciberneticas_mx");
    } else if (action === "demo-search") {
      setSearchInput((prev) => {
        const next = prev.trim().toLowerCase() === "saltillo" ? "" : "Saltillo";
        setQ(next);
        return next;
      });
      searchInputRef.current?.focus();
    } else if (action === "cycle-rail-tab") {
      setRailCollapsed(false);
      setRailTab((prev) =>
        prev === "patrol" ? "sources" : prev === "sources" ? "places" : "patrol"
      );
    } else if (action === "toggle-tiktok") {
      setMedia((prev) => (prev === "tiktok" ? "" : "tiktok"));
    } else if (action === "open-add-source") {
      closeTutorial(tutorialSkipNext);
      openSourcesModal("suggest");
    }
  }, [category, closeTutorial, openSourcesModal, selectCategory, tutorialSkipNext]);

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

  const displayedItems = useMemo(() => visibleItems.slice(0, renderLimit), [visibleItems, renderLimit]);

  useEffect(() => {
    if (renderLimit >= visibleItems.length) return undefined;
    const node = loadMoreRef.current;
    if (!node || typeof IntersectionObserver === "undefined") return undefined;
    const obs = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setRenderLimit((prev) => prev + 24);
        }
      },
      { rootMargin: "480px 0px" }
    );
    obs.observe(node);
    return () => obs.disconnect();
  }, [renderLimit, visibleItems.length]);

  useEffect(() => {
    const onKeyDown = (e) => {
      const tag = (e.target && e.target.tagName) || "";
      const isEditing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdPaletteOpen((prev) => !prev);
      } else if (!isEditing && e.key === "/") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.altKey && e.key.toLowerCase() === "d") {
        e.preventDefault();
        toggleTema();
      } else if (e.altKey && e.key.toLowerCase() === "g") {
        e.preventDefault();
        setGroupEvents((prev) => !prev);
      } else if (e.altKey && e.key.toLowerCase() === "v") {
        e.preventDefault();
        changeLayoutMode(layoutMode === "cards" ? "table" : "cards");
      } else if (!isEditing && !e.ctrlKey && !e.metaKey && !e.altKey && e.key === "1") {
        e.preventDefault();
        selectCategory("poblacional");
      } else if (!isEditing && !e.ctrlKey && !e.metaKey && !e.altKey && e.key === "2") {
        e.preventDefault();
        selectCategory("ciberseguridad");
      } else if (!isEditing && !e.ctrlKey && !e.metaKey && !e.altKey && e.key === "3") {
        e.preventDefault();
        selectCategory("ciberneticas_mx");
      } else if (!isEditing && !e.ctrlKey && !e.metaKey && !e.altKey && e.key === "4") {
        e.preventDefault();
        selectCategory("");
      } else if (e.key === "Escape") {
        if (cmdPaletteOpen) setCmdPaletteOpen(false);
        else if (videowallOpen) return;
        else if (briefingModalOpen) setBriefingModalOpen(false);
        else if (analyticsModalOpen) setAnalyticsModalOpen(false);
        else if (tutorialOpen) closeTutorial(false);
        else if (watchModalOpen) setWatchModalOpen(false);
        else if (sourcesModalOpen) setSourcesModalOpen(false);
        else if (authModalOpen) setAuthModalOpen(false);
        else if (secModalOpen) setSecModalOpen(false);
        else if (waConfigOpen) setWaConfigOpen(false);
        else if (fichaItem) setFichaItem(null);
        else if (detailItem) setDetailItem(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [analyticsModalOpen, authModalOpen, briefingModalOpen, changeLayoutMode, closeTutorial, cmdPaletteOpen, detailItem, fichaItem, layoutMode, secModalOpen, selectCategory, sourcesModalOpen, toggleTema, tutorialOpen, videowallOpen, waConfigOpen, watchModalOpen]);

  async function handleScan() {
    setScanning(true);
    setError(null);
    setNotice("Escaneando Facebook primero en tiempo real...");
    try {
      const res = await apiFetch("/api/scan?include_seen=true&only_with_image=true&background=true", {
        method: "POST",
      });
      if (res.status === 429) {
        throw new Error("Demasiadas solicitudes de análisis; espera un minuto.");
      }
      if (!res.ok) throw new Error("Error ejecutando análisis de fuentes");
      const data = await res.json();
      if (data.skipped) {
        setNotice("Ya hay un análisis en curso; actualizando resultados en vivo...");
      }
      await loadData(true);
    } catch (err) {
      setScanning(false);
      setError(err.message || "Falló el análisis de fuentes");
    }
  }

  const markItemStatus = useCallback(async (uid, nextStatus) => {
    if (!uid) return;
    itemsClientCacheRef.current.clear();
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
      const res = await apiFetch(`/api/items/${encodeURIComponent(uid)}/status`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      const data = await res.json().catch(() => ({}));
      if (data?.handled_by) {
        setItems((prev) =>
          prev.map((it) => (it.uid === uid ? { ...it, handled_by: data.handled_by } : it))
        );
        setDetailItem((prev) =>
          prev && prev.uid === uid ? { ...prev, handled_by: data.handled_by } : prev
        );
      }
    } catch {
      // ignore offline toggle error
    }
  }, []);

  const saveItemNote = useCallback(async (uid, note) => {
    if (!uid) return { ok: false };
    try {
      const res = await apiFetch(`/api/items/${encodeURIComponent(uid)}/note`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ note }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { ok: false };
      const savedNote = data.operator_note ?? note;
      const savedBy = data.handled_by;
      itemsClientCacheRef.current.clear();
      setItems((prev) =>
        prev.map((it) =>
          it.uid === uid
            ? { ...it, operator_note: savedNote, ...(savedBy ? { handled_by: savedBy } : {}) }
            : it
        )
      );
      setDetailItem((prev) =>
        prev && prev.uid === uid
          ? { ...prev, operator_note: savedNote, ...(savedBy ? { handled_by: savedBy } : {}) }
          : prev
      );
      return { ok: true, operator_note: savedNote };
    } catch {
      return { ok: false };
    }
  }, []);

  const toggleItemPin = useCallback(async (uid, currentlyPinned) => {
    if (!uid) return;
    const nextPinned = !currentlyPinned;
    itemsClientCacheRef.current.clear();
    setItems((prev) => prev.map((it) => (it.uid === uid ? { ...it, pinned: nextPinned } : it)));
    setDetailItem((prev) => (prev && prev.uid === uid ? { ...prev, pinned: nextPinned } : prev));
    setFichaItem((prev) => (prev && prev.uid === uid ? { ...prev, pinned: nextPinned } : prev));
    setStats((prev) => ({
      ...prev,
      pinned_count: Math.max(0, (prev.pinned_count || 0) + (nextPinned ? 1 : -1)),
    }));
    try {
      const res = await apiFetch(`/api/items/${encodeURIComponent(uid)}/pin`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pinned: nextPinned }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error("Error guardando fijado");
      if (data?.handled_by) {
        setItems((prev) =>
          prev.map((it) => (it.uid === uid ? { ...it, handled_by: data.handled_by } : it))
        );
        setDetailItem((prev) =>
          prev && prev.uid === uid ? { ...prev, handled_by: data.handled_by } : prev
        );
      }
      toast.success(nextPinned ? "Nota fijada en seguimiento de turno" : "Nota removida de fijadas");
    } catch {
      toast.error("No se pudo actualizar el fijado");
    }
  }, []);

  const adjustItemScore = useCallback(async (uid, nextScore) => {
    if (!uid) return;
    try {
      const res = await apiFetch(`/api/items/${encodeURIComponent(uid)}/score`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ score: Number(nextScore) }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "No se pudo ajustar score");
      itemsClientCacheRef.current.clear();
      setItems((prev) =>
        prev.map((it) =>
          it.uid === uid
            ? {
                ...it,
                score: data.score,
                breakdown: data.breakdown,
                criteria: data.criteria,
                ...(data.handled_by ? { handled_by: data.handled_by } : {}),
              }
            : it
        )
      );
      setDetailItem((prev) =>
        prev && prev.uid === uid
          ? {
              ...prev,
              score: data.score,
              breakdown: data.breakdown,
              criteria: data.criteria,
              ...(data.handled_by ? { handled_by: data.handled_by } : {}),
            }
          : prev
      );
      toast.success(`Prioridad ajustada manualmente a ${data.score}/100`);
      loadData(true);
    } catch (err) {
      toast.error(err.message || "Error ajustando score");
    }
  }, [loadData]);

  const reevaluateItem = useCallback(async (uid) => {
    if (!uid) return;
    try {
      const res = await apiFetch(`/api/items/${encodeURIComponent(uid)}/reevaluate`, {
        method: "POST",
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.item) throw new Error(data.detail || "No se pudo re-evaluar");
      itemsClientCacheRef.current.clear();
      setItems((prev) => prev.map((it) => (it.uid === uid ? { ...it, ...data.item } : it)));
      setDetailItem((prev) => (prev && prev.uid === uid ? { ...prev, ...data.item } : prev));
      toast.success(
        data.mode === "ai"
          ? `Nota re-evaluada con IA (${data.item.score}/100)`
          : `Recalibrada con Motor v6 (${data.item.score}/100)`
      );
      loadData(true);
    } catch (err) {
      toast.error(err.message || "Error re-evaluando la nota");
    }
  }, [loadData]);

  useEffect(() => {
    const onScroll = () => {
      const down = window.scrollY > 240;
      setIsScrolledDown(down);
      if (window.scrollY < 120) {
        setPendingNewCount(0);
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    const onNavKey = (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (
        videowallOpen ||
        briefingModalOpen ||
        analyticsModalOpen ||
        cmdPaletteOpen ||
        tutorialOpen ||
        watchModalOpen ||
        sourcesModalOpen ||
        authModalOpen ||
        secModalOpen ||
        waConfigOpen ||
        fichaItem
      ) {
        return;
      }
      const tag = (e.target && e.target.tagName) || "";
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const k = e.key.toLowerCase();
      if (k === "j" && displayedItems.length > 0) {
        e.preventDefault();
        setFocusedIdx((prev) => {
          const next = Math.min(displayedItems.length - 1, prev + 1);
          requestAnimationFrame(() => {
            document.querySelector(`[data-card-idx="${next}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
          });
          return next;
        });
      } else if (k === "k" && displayedItems.length > 0) {
        e.preventDefault();
        setFocusedIdx((prev) => {
          const next = prev <= 0 ? 0 : prev - 1;
          requestAnimationFrame(() => {
            document.querySelector(`[data-card-idx="${next}"]`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
          });
          return next;
        });
      } else if (k === "e" && focusedIdx >= 0 && displayedItems[focusedIdx]) {
        e.preventDefault();
        setDetailItem(displayedItems[focusedIdx]);
      } else if (k === "r") {
        const target = detailItem || (focusedIdx >= 0 ? displayedItems[focusedIdx] : null);
        if (target) {
          e.preventDefault();
          markItemStatus(target.uid, target.status === "reviewed" ? "detected" : "reviewed");
        }
      } else if (k === "p") {
        const target = detailItem || (focusedIdx >= 0 ? displayedItems[focusedIdx] : null);
        if (target) {
          e.preventDefault();
          toggleItemPin(target.uid, !!target.pinned);
        }
      } else if (k === "b") {
        e.preventDefault();
        setBriefingModalOpen(true);
      }
    };
    window.addEventListener("keydown", onNavKey);
    return () => window.removeEventListener("keydown", onNavKey);
  }, [analyticsModalOpen, authModalOpen, briefingModalOpen, cmdPaletteOpen, detailItem, displayedItems, fichaItem, focusedIdx, markItemStatus, secModalOpen, sourcesModalOpen, toggleItemPin, tutorialOpen, videowallOpen, waConfigOpen, watchModalOpen]);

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

  function selectMedia(nextMedia) {
    setMedia(nextMedia);
  }

  function clearAllFilters() {
    setCategory("poblacional");
    setMedia("");
    setAxis("");
    setPlace("");
    setRegion("");
    setSource("");
    setSourceQuery("");
    setSourceChannel("all");
    setPlaceQuery("");
    setScope("");
    setStatusFilter("");
    setHours(0);
    setOnlyMatched(false);
    setOnlyCorroborated(false);
    setOnlyWatch(false);
    setOnlyPinned(false);
    setHideNoise(false);
    setSearchInput("");
    setQ("");
    setMinScore(0);
    setMaxScore(100);
    setSort("recent_relevant");
  }

  const applyTopicQuery = useCallback((topic) => {
    setSearchInput((prev) => {
      const same = prev.trim().toLowerCase() === topic.toLowerCase();
      const nextVal = same ? "" : topic;
      setQ(nextVal);
      return nextVal;
    });
  }, []);

  const handleCardPlace = useCallback((p) => {
    setPlace((prev) => (prev === p ? "" : p));
  }, []);

  const handleCardSource = useCallback((src) => {
    setSource((prev) => (prev === src ? "" : src));
  }, []);

  const handleCardCategory = useCallback(
    (cat) => {
      selectCategory(category === cat ? "" : cat);
    },
    [category, selectCategory]
  );

  const handleCardAxis = useCallback((ax) => {
    setAxis((prev) => (prev === ax ? "" : ax));
  }, []);

  const handleCardScope = useCallback((sc) => {
    setScope((prev) => (prev === sc ? "" : sc));
  }, []);

  const handleCardToggleCluster = useCallback((uid) => {
    setExpandedClusters((prev) => ({ ...prev, [uid]: !prev[uid] }));
  }, []);

  const handleCardToggleReview = useCallback(
    (uid, wasReviewed) => {
      markItemStatus(uid, wasReviewed ? "detected" : "reviewed");
    },
    [markItemStatus]
  );

  const handleCardOpenDetail = useCallback((item) => {
    setDetailItem(item);
  }, []);

  const handleCardOpenFicha = useCallback(
    (item) => {
      setFichaItem(item);
      setFichaText(buildWhatsAppLine(item));
      setFichaStatus("");
    },
    [buildWhatsAppLine]
  );

  const handleCardCopyImage = useCallback(
    (item) => copyImageForWhatsApp(item),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [markItemStatus]
  );

  const handleCardCopyText = useCallback(
    (item) => copyTextForWhatsApp(item),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [markItemStatus]
  );

  const handleCardSendWa = useCallback(
    (item) => sendToWhatsAppWithImage(item),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [markItemStatus, waConfig]
  );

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
  const keepDays = stats.media_cache_keep_days || 10;
  const cacheFiles = stats.media_cache_files ?? stats.with_image;

  const activeChips = [];
  if (category && category !== "poblacional") {
    activeChips.push({
      key: "category",
      label: `Categoría: ${CATEGORY_LABELS[category] || category}`,
      onClear: () => selectCategory("poblacional"),
    });
  } else if (category === "") {
    activeChips.push({
      key: "category",
      label: "Categoría: Todas",
      onClear: () => selectCategory("poblacional"),
    });
  }
  if (media) {
    activeChips.push({
      key: "media",
      label: `Medio: ${MEDIA_LABELS[media] || media}`,
      onClear: () => setMedia(""),
    });
  }
  if (axis) {
    activeChips.push({
      key: "axis",
      label: `Sub-eje: ${axis}`,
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
      label: `Página: ${cleanSourceName(source)}`,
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
  if (onlyCorroborated) {
    activeChips.push({
      key: "onlyCorroborated",
      label: "×2+ medios",
      onClear: () => setOnlyCorroborated(false),
    });
  }
  if (onlyWatch) {
    activeChips.push({
      key: "onlyWatch",
      label: "Solo Vigilancia Especial",
      onClear: () => setOnlyWatch(false),
    });
  }
  if (onlyPinned) {
    activeChips.push({
      key: "onlyPinned",
      label: "Solo Fijadas",
      onClear: () => setOnlyPinned(false),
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

  const allActiveSources = stats.active_sources || [];
  const getSourceMedia = (s) => {
    if (s.media && MEDIA_SHORT[s.media]) return s.media;
    const tags = (s.tags || []).map((t) => String(t).toLowerCase());
    const name = String(s.name || "").toLowerCase();
    if (tags.includes("tiktok") || name.startsWith("tiktok")) return "tiktok";
    if (tags.includes("instagram") || name.startsWith("instagram")) return "instagram";
    if (tags.includes("telegram") || tags.includes("tg") || name.startsWith("telegram")) return "telegram";
    if (tags.includes("youtube") || tags.includes("yt") || name.startsWith("youtube")) return "youtube";
    if (tags.includes("x") || tags.includes("twitter") || name.startsWith("x /")) return "x";
    if (tags.includes("facebook") || name.startsWith("facebook")) return "facebook";
    if (
      tags.includes("reddit") ||
      tags.includes("foros") ||
      tags.includes("4chan") ||
      (tags.includes("osint") && !tags.includes("webrss") && !name.startsWith("web rss")) ||
      name.startsWith("reddit") ||
      name.startsWith("osint") ||
      name.startsWith("4chan")
    )
      return "reddit";
    return "web";
  };
  const srcFbCount = allActiveSources.filter((s) => getSourceMedia(s) === "facebook").length;
  const srcIgCount = allActiveSources.filter((s) => getSourceMedia(s) === "instagram").length;
  const srcXCount = allActiveSources.filter((s) => getSourceMedia(s) === "x").length;
  const srcTtCount = allActiveSources.filter((s) => getSourceMedia(s) === "tiktok").length;
  const srcTgCount = allActiveSources.filter((s) => getSourceMedia(s) === "telegram").length;
  const srcYtCount = allActiveSources.filter((s) => getSourceMedia(s) === "youtube").length;
  const srcRdCount = allActiveSources.filter((s) => getSourceMedia(s) === "reddit").length;
  const srcWebCount = allActiveSources.filter((s) => getSourceMedia(s) === "web").length;
  const pobTotal =
    stats.by_category?.poblacional ??
    (axisCountMap["Estatal"] || 0) + (axisCountMap["Federal"] || 0);
  const ciberTotal = stats.by_category?.ciberseguridad ?? (axisCountMap["Ciberseguridad"] || 0);
  const ciberMxTotal = stats.by_category?.ciberneticas_mx ?? (axisCountMap["Cibernéticas MX"] || 0);
  const activeCatTotal =
    category === "poblacional"
      ? pobTotal
      : category === "ciberseguridad"
      ? ciberTotal
      : category === "ciberneticas_mx"
      ? ciberMxTotal
      : stats.with_image || stats.total;
  const activeCatCrit =
    category === "poblacional"
      ? stats.category_critical?.poblacional || 0
      : category === "ciberseguridad"
      ? stats.category_critical?.ciberseguridad || 0
      : category === "ciberneticas_mx"
      ? stats.category_critical?.ciberneticas_mx || 0
      : stats.critical_count || 0;
  const pendingTotal = Math.max(0, (stats.total || 0) - (stats.dispatched_count || 0));

  const activeRedAlerts = useMemo(() => {
    const map = new Map();
    [
      ...(stats.intelligence?.red_alerts?.items || []),
      ...items.filter(
        (it) => (it.score || 0) >= 100 && it.status !== "dispatched" && it.status !== "dismissed"
      ),
    ].forEach((it) => {
      if (!it || !it.uid || ackedRedAlertUids.includes(it.uid)) return;
      if (!map.has(it.uid)) {
        map.set(it.uid, it);
      }
    });
    return Array.from(map.values());
  }, [ackedRedAlertUids, items, stats.intelligence?.red_alerts?.items]);

  useEffect(() => {
    if (typeof document === "undefined") return undefined;
    const defaultTitle = "SIPAC Coahuila — Guardia de Patrullaje Cibernético";
    if (!activeRedAlerts.length) {
      document.title = defaultTitle;
      return undefined;
    }
    let flip = false;
    const topPlace = activeRedAlerts[0].place || "COAHUILA";
    const alertTitle = `🔴 ALERTA 100 · ${topPlace} — SIPAC`;
    document.title = alertTitle;
    const id = window.setInterval(() => {
      flip = !flip;
      document.title = flip ? defaultTitle : alertTitle;
    }, 1200);
    return () => {
      window.clearInterval(id);
      document.title = defaultTitle;
    };
  }, [activeRedAlerts]);
  const mediaCounts = stats.by_category_media?.[category || "all"] || stats.by_media || {
    all: stats.with_image || stats.total,
    social: 0,
    facebook: 0,
    instagram: 0,
    x: 0,
    tiktok: 0,
    telegram: 0,
    youtube: 0,
    reddit: 0,
    web: 0,
  };
  const isScanActive = scanning || Boolean(stats.auto_scan?.running);
  const scanPhase = stats.auto_scan?.phase;
  const scanLiveSaved = stats.auto_scan?.live_saved || 0;
  const rssPort = (() => {
    try {
      return new URL(stats.rsshub?.url || "http://localhost:18120").port || "18120";
    } catch {
      return "18120";
    }
  })();
  const normText = (s) =>
    String(s || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase();

  useEffect(() => {
    if (notice) {
      toast.info(notice, { id: "sipac-notice", duration: 4200 });
    }
  }, [notice]);

  useEffect(() => {
    if (error) {
      toast.error(error, { id: "sipac-error", duration: 6000 });
    }
  }, [error]);

  const railSourcesChannelFiltered = useMemo(() => {
    return allActiveSources.filter((src) => {
      const m = getSourceMedia(src);
      if (sourceChannel === "fb" && m !== "facebook") return false;
      if (sourceChannel === "ig" && m !== "instagram") return false;
      if (sourceChannel === "x" && m !== "x") return false;
      if (sourceChannel === "tiktok" && m !== "tiktok") return false;
      if (sourceChannel === "tg" && m !== "telegram") return false;
      if (sourceChannel === "yt" && m !== "youtube") return false;
      if (sourceChannel === "rd" && m !== "reddit") return false;
      if (sourceChannel === "web" && m !== "web") return false;
      return true;
    });
  }, [allActiveSources, sourceChannel]);

  const railSourcesFuse = useMemo(
    () =>
      new Fuse(railSourcesChannelFiltered, {
        keys: ["name", "tags"],
        threshold: 0.36,
        ignoreLocation: true,
      }),
    [railSourcesChannelFiltered]
  );

  const filteredRailSources = useMemo(() => {
    const qStr = sourceQuery.trim();
    if (!qStr) return railSourcesChannelFiltered;
    return railSourcesFuse.search(qStr).map((r) => r.item);
  }, [railSourcesChannelFiltered, railSourcesFuse, sourceQuery]);

  const allPlacesPool = useMemo(
    () => ["COAHUILA", "CIBERSEGURIDAD", "NACIONAL", ...municipalities],
    [municipalities]
  );

  const railPlacesFuse = useMemo(
    () => new Fuse(allPlacesPool, { threshold: 0.36, ignoreLocation: true }),
    [allPlacesPool]
  );

  const filteredRailPlaces = useMemo(() => {
    const qStr = placeQuery.trim();
    if (!qStr) return allPlacesPool;
    return railPlacesFuse.search(qStr).map((r) => r.item);
  }, [allPlacesPool, placeQuery, railPlacesFuse]);

  const healthBucketFiltered = useMemo(() => {
    return (healthData?.items || []).filter((r) => {
      if (healthStatusFilter !== "all" && r.health_state !== healthStatusFilter) return false;
      if (healthChannelFilter !== "all" && r.channel !== healthChannelFilter) return false;
      return true;
    });
  }, [healthChannelFilter, healthData?.items, healthStatusFilter]);

  const healthFuse = useMemo(
    () =>
      new Fuse(healthBucketFiltered, {
        keys: ["name", "last_error"],
        threshold: 0.38,
        ignoreLocation: true,
      }),
    [healthBucketFiltered]
  );

  const filteredHealthItems = useMemo(() => {
    const qStr = healthQuery.trim();
    if (!qStr) return healthBucketFiltered;
    return healthFuse.search(qStr).map((r) => r.item);
  }, [healthBucketFiltered, healthFuse, healthQuery]);

  const railSourcesVirtualizer = useVirtualizer({
    count: filteredRailSources.length,
    getScrollElement: () => railSourcesParentRef.current,
    estimateSize: () => 29,
    overscan: 12,
  });

  const healthListVirtualizer = useVirtualizer({
    count: filteredHealthItems.length,
    getScrollElement: () => healthListParentRef.current,
    estimateSize: () => 54,
    overscan: 10,
  });

  return (
    <>
      <header className="cmd-bar">
        <div className="cmd-bar__left">
          <button
            type="button"
            className="cmd-icon-btn"
            onClick={() => setRailCollapsed((p) => !p)}
            title={railCollapsed ? "Mostrar panel lateral" : "Ocultar panel lateral"}
            aria-label={railCollapsed ? "Mostrar panel lateral" : "Ocultar panel lateral"}
            aria-expanded={!railCollapsed}
          >
            {railCollapsed ? (
              <PanelLeftOpen size={15} aria-hidden="true" />
            ) : (
              <PanelLeftClose size={15} aria-hidden="true" />
            )}
          </button>

          <div
            className="cmd-brand"
            title="SIPAC Coahuila — Sistema de Inteligencia y Patrullaje Cibernético · SSP Coahuila"
          >
            <div className="cmd-brand__logos">
              <img src="/img/logo-cibernetica.png" alt="Policía Cibernética" className="cmd-brand__logo" />
              <img src="/img/logo-policia.png" alt="Policía Estatal" className="cmd-brand__logo" />
            </div>
            <div className="cmd-brand__text">
              <div className="cmd-brand__row">
                <span className="cmd-brand__title">SIPAC</span>
                <span
                  className={`cmd-live-dot ${isScanActive ? "is-scanning" : ""}`}
                  title={
                    isScanActive
                      ? `Escaneando (${scanPhase || "fuentes"})`
                      : `Auto-escaneo cada ${stats.auto_scan?.interval_seconds || 60}s`
                  }
                />
              </div>
              <span className="cmd-brand__sub">SSP Coahuila</span>
            </div>
          </div>

          <div className="cmd-search" data-tour="cmd-search">
            <Search size={13} className="cmd-search__icon" aria-hidden="true" />
            <input
              ref={searchInputRef}
              className="cmd-search__input"
              type="search"
              placeholder="Buscar municipio, delito, página o tema..."
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
            {!searchInput ? (
              <kbd className="cmd-search__kbd mono" aria-hidden="true">/</kbd>
            ) : (
              <button
                type="button"
                className="cmd-search__clear"
                onClick={() => {
                  setSearchInput("");
                  setQ("");
                  searchInputRef.current?.focus();
                }}
                aria-label="Limpiar búsqueda"
              >
                ×
              </button>
            )}
          </div>
        </div>

        <nav className="cmd-bar__center" aria-label="Grandes categorías de patrullaje">
          <div className="cmd-macro" role="tablist" data-tour="macro-tabs">
            <button
              type="button"
              role="tab"
              aria-selected={category === "poblacional"}
              className={`cmd-macro__btn cmd-macro__btn--pob ${
                category === "poblacional" ? "active" : ""
              }`}
              onClick={() => selectCategory("poblacional")}
              title="Seguridad pública, operativa, social y territorial (tecla 1)"
            >
              <Users size={13} aria-hidden="true" />
              <span>Poblacional</span>
              <span className="cmd-macro__count mono">{pobTotal}</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={category === "ciberseguridad"}
              className={`cmd-macro__btn cmd-macro__btn--ciber ${
                category === "ciberseguridad" ? "active" : ""
              }`}
              onClick={() => selectCategory("ciberseguridad")}
              title="Delitos cibernéticos, AMIDCI, phishing, filtraciones y hackeos (tecla 2)"
            >
              <ShieldAlert size={13} aria-hidden="true" />
              <span>Ciberseguridad</span>
              <span className="cmd-macro__count mono">{ciberTotal}</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={category === "ciberneticas_mx"}
              className={`cmd-macro__btn cmd-macro__btn--cibermx ${
                category === "ciberneticas_mx" ? "active" : ""
              }`}
              onClick={() => selectCategory("ciberneticas_mx")}
              title="Policías y Unidades Cibernéticas de los otros 31 estados de México + CERT-MX (tecla 3)"
            >
              <Radio size={13} aria-hidden="true" />
              <span>Cibernéticas MX</span>
              <span className="cmd-macro__count mono">{ciberMxTotal}</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={category === ""}
              className={`cmd-macro__btn ${category === "" ? "active" : ""}`}
              onClick={() => selectCategory("")}
              title="Ver todas las categorías (tecla 4)"
            >
              <span>Todas</span>
              <span className="cmd-macro__count mono">{stats.with_image || stats.total}</span>
            </button>
          </div>
        </nav>

        <div className="cmd-bar__right" data-tour="cmd-tools">
          <div className="cmd-sys-strip" role="group" aria-label="Herramientas de guardia">
            <LiveClock />

            <button
              type="button"
              className={`cmd-sys-cell cmd-sys-cell--btn ${critAlertsEnabled ? "ok" : ""}`}
              onClick={toggleCritAlerts}
              aria-label={`Alertas discretas de escritorio y sonido (${critAlertMin}+)`}
              aria-pressed={critAlertsEnabled}
              title={
                critAlertsEnabled
                  ? `Alertas ${critAlertMin}+ y Vigilancia ACTIVAS${sseConnected ? " · Canal SSE en vivo" : " · Sondeo respaldo"} (clic para silenciar)`
                  : `Activar alertas discretas de escritorio y sonido (umbral ${critAlertMin}+)`
              }
            >
              {critAlertsEnabled ? <Bell size={13} aria-hidden="true" /> : <BellOff size={13} aria-hidden="true" />}
              <span>{critAlertsEnabled ? (critAlertMin === 100 ? "100" : `${critAlertMin}+`) : "Silencio"}</span>
            </button>

            {critAlertsEnabled && (
              <button
                type="button"
                className="cmd-sys-cell cmd-sys-cell--btn cmd-sys-cell--thresh mono"
                onClick={cycleCritAlertMin}
                title="Cambiar umbral de alerta sonora/escritorio (92+ → 100 → 85+)"
                aria-label="Cambiar umbral de alerta"
              >
                {critAlertMin === 100 ? "Solo 100" : `≥${critAlertMin}`}
              </button>
            )}

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={() => openConfigModal("alerts")}
              aria-label="Configurar Telegram y Webhook para alertas"
              title={
                stats.alert_channels_configured === false
                  ? "Sin configurar: pega tu Bot de Telegram o Webhook para recibir alertas 100 fuera del navegador"
                  : "Configurar Bot de Telegram o Webhook (Discord / Teams) para alertas 100 y Vigilancia"
              }
            >
              <FaTelegram size={13} aria-hidden="true" />
              <span>Bot/Hook</span>
              {stats.alert_channels_configured === false && (
                <i className="cmd-dot-warn" aria-hidden="true" />
              )}
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={() => setBriefingModalOpen(true)}
              aria-label="Generar Parte o Corte de Turno para WhatsApp"
              title="Generar Parte / Corte de Turno para WhatsApp (tecla B)"
            >
              <ClipboardList size={13} aria-hidden="true" />
              <span>Parte</span>
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={() => setAuditModalOpen(true)}
              aria-label="Abrir auditoría del turno"
              title="Auditoría del Turno: quién revisó, fijó o cambió prioridad"
            >
              <History size={13} aria-hidden="true" />
              <span>Auditoría</span>
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn cmd-sys-cell--op"
              onClick={editOperatorName}
              aria-label="Configurar nombre de operador de guardia"
              title={operatorName ? `Operador activo: ${operatorName} (clic para cambiar)` : "Definir tu nombre de operador en LAN"}
            >
              <UserCheck size={13} aria-hidden="true" />
              <span>{operatorName || "Guardia"}</span>
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={() => setAnalyticsModalOpen(true)}
              aria-label="Mapa territorial y gráficas de Coahuila"
              title="Mapa interactivo de los 38 municipios y gráficas operativas"
            >
              <MapPin size={13} aria-hidden="true" />
              <span>Mapa</span>
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={() => setVideowallOpen(true)}
              aria-label="Modo Monitor Videowall C4"
              title="Modo Monitor / Videowall C4 (pantalla completa para TV o monitor secundario)"
            >
              <Tv size={13} aria-hidden="true" />
              <span>C4</span>
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={toggleTema}
              aria-label="Cambiar tema oscuro o claro"
              aria-pressed={tema === "oscuro"}
              title={tema === "oscuro" ? "Modo claro (Alt+D)" : "Modo oscuro (Alt+D)"}
            >
              {tema === "oscuro" ? <Sun size={13} aria-hidden="true" /> : <Moon size={13} aria-hidden="true" />}
            </button>

            <button
              type="button"
              className="cmd-sys-cell cmd-sys-cell--btn"
              onClick={openTutorialModal}
              aria-label="Abrir guía interactiva de uso"
              title="Guía interactiva paso a paso (Tutorial SIPAC)"
            >
              <HelpCircle size={13} aria-hidden="true" />
              <span>Guía</span>
            </button>
          </div>

          <div className="cmd-actions">
            <button
              type="button"
              className="btn btn-outline btn-compact btn-watch-trigger"
              onClick={openWatchModal}
              title="Vigilancia Especial de turno por palabra clave, placa o financiera"
            >
              <Crosshair size={13} aria-hidden="true" />
              <span>Vigilancia</span>
              {(stats.watch_terms_count || 0) > 0 && (
                <span className="btn-badge-count btn-badge-count--watch mono">
                  {stats.watch_terms_count}
                </span>
              )}
            </button>
            <button
              type="button"
              data-tour="add-source"
              className="btn btn-outline btn-compact btn-add-source"
              onClick={() => openSourcesModal("suggest")}
              title="Sugerir o administrar nuevas páginas, grupos o cuentas RSS"
            >
              <PlusCircle size={13} aria-hidden="true" />
              <span>+ Fuente</span>
              {(stats.pending_suggestions_count || 0) > 0 && (
                <span className="btn-badge-count mono">{stats.pending_suggestions_count}</span>
              )}
            </button>
            <button
              type="button"
              className="btn btn-primary btn-compact"
              onClick={handleScan}
              disabled={isScanActive}
            >
              <Radio size={13} className={isScanActive ? "spin" : ""} aria-hidden="true" />
              <span>
                {!isScanActive
                  ? "Escanear"
                  : `${
                      scanPhase === "facebook"
                        ? "Redes..."
                        : scanPhase === "x_cyber_web"
                        ? "X/RSS..."
                        : scanPhase === "ai"
                        ? "IA..."
                        : "Escaneo..."
                    }${scanLiveSaved > 0 ? ` +${scanLiveSaved}` : ""}`}
              </span>
            </button>
          </div>
        </div>
      </header>

      <main className="shell shell--pro">
        <div className={`workspace workspace--pro ${railCollapsed ? "workspace--collapsed" : ""}`}>
          {!railCollapsed && (
            <aside className="rail" data-tour="rail-panel" aria-label="Filtros tácticos de patrullaje">
              <div className="rail-tabs" role="tablist">
                <button
                  type="button"
                  role="tab"
                  aria-selected={railTab === "patrol"}
                  className={`rail-tab ${railTab === "patrol" ? "active" : ""}`}
                  onClick={() => setRailTab("patrol")}
                >
                  Patrulla
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={railTab === "sources"}
                  className={`rail-tab ${railTab === "sources" ? "active" : ""}`}
                  onClick={() => setRailTab("sources")}
                >
                  Fuentes <span className="mono">{allActiveSources.length}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={railTab === "places"}
                  className={`rail-tab ${railTab === "places" ? "active" : ""}`}
                  onClick={() => setRailTab("places")}
                >
                  Municipios <span className="mono">38</span>
                </button>
              </div>

              {railTab === "patrol" && (
                <div className="rail-scroll">
                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        {category === "ciberseguridad" ? (
                          <ShieldAlert size={11} aria-hidden="true" />
                        ) : (
                          <Crosshair size={11} aria-hidden="true" />
                        )}
                        <span>
                          {category === "ciberseguridad"
                            ? "Objetivos Top Ciberseguridad"
                            : "Objetivos Top Guardia"}
                        </span>
                      </span>
                    </div>
                    <div className="top-target-grid">
                      {(category === "ciberseguridad"
                        ? [
                            { query: "cibernética", label: "AMIDCI / Ciberpol." },
                            { query: "phishing", label: "Phishing / Estafa" },
                            { query: "filtración", label: "Filtración Datos" },
                            { query: "ransomware", label: "Ransomware / CVE" },
                          ]
                        : [
                            { query: "Ricardo Mejía", label: "Ricardo Mejía" },
                            { query: "Tania Flores", label: "Tania Flores" },
                            { query: "Antonio Flores", label: "Antonio Flores" },
                            { query: "comandante", label: "Comandantes" },
                          ]
                      ).map((tgt) => {
                        const isTgtActive = q.toLowerCase() === tgt.query.toLowerCase();
                        return (
                          <button
                            key={tgt.query}
                            type="button"
                            className={`target-row ${
                              category === "ciberseguridad" ? "target-row--ciber" : ""
                            } ${isTgtActive ? "active" : ""}`}
                            onClick={() => {
                              setCategory(category === "ciberseguridad" ? "ciberseguridad" : "poblacional");
                              applyTopicQuery(tgt.query);
                            }}
                            title={`Prioridad crítica · Filtrar ${tgt.label}`}
                          >
                            <span className="target-row__dot" aria-hidden="true" />
                            <span className="target-row__label">{tgt.label}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span>Nivel de impacto</span>
                      <span className="mono">{stats.total || 0}</span>
                    </div>
                    <div className="nav-list">
                      {TIERS.map((tier) => {
                        const cnt = stats.tier_counts?.[tier.key] || 0;
                        const pct = stats.total > 0 ? Math.min(100, Math.round((cnt / stats.total) * 100)) : 0;
                        const isActive = minScore === tier.min && maxScore === tier.max;
                        return (
                          <button
                            key={tier.key}
                            type="button"
                            className={`rail-row rail-row--tier ${isActive ? "active" : ""}`}
                            onClick={() => selectTier(tier)}
                          >
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                              <span className={`tier-dot ${tier.cls}`} />
                              <span>{tier.label}</span>
                            </span>
                            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                              <span className="tier-row-bar" aria-hidden="true">
                                <span className={`tier-row-bar__fill ${tier.cls}`} style={{ width: `${pct}%` }} />
                              </span>
                              <span className="nav-count mono">{cnt}</span>
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span>Accesos rápidos</span>
                      {activeChips.length > 0 && (
                        <button type="button" className="rail-link-clear" onClick={clearAllFilters}>
                          Limpiar
                        </button>
                      )}
                    </div>
                    <div className="unit-card__quick">
                      <button
                        type="button"
                        className={`quick-pill ${scope === "colectivo_masivo" ? "active" : ""}`}
                        onClick={() => setScope((prev) => (prev === "colectivo_masivo" ? "" : "colectivo_masivo"))}
                      >
                        Colectivo 2+
                      </button>
                      <button
                        type="button"
                        className={`quick-pill ${media === "social" ? "active" : ""}`}
                        onClick={() => selectMedia(media === "social" ? "" : "social")}
                      >
                        Redes Sociales
                      </button>
                      <button
                        type="button"
                        className={`quick-pill ${q.toLowerCase() === "tendencias / viral / farándula" ? "active" : ""}`}
                        onClick={() => {
                          setHideNoise(false);
                          applyTopicQuery("Tendencias / Viral / Farándula");
                        }}
                      >
                        Viral / Farándula
                      </button>
                    </div>
                  </div>

                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        <FaHashtag size={10} aria-hidden="true" />
                        <span>Hashtags de patrullaje</span>
                      </span>
                      {category !== "ciberseguridad" && category !== "ciberneticas_mx" && (
                        <div className="hashtag-switch" role="group" aria-label="Grupo de hashtags">
                          <button
                            type="button"
                            className={`hashtag-switch__btn ${hashtagGroup === "temas" ? "active" : ""}`}
                            onClick={() => setHashtagGroup("temas")}
                          >
                            Temas
                          </button>
                          <button
                            type="button"
                            className={`hashtag-switch__btn ${hashtagGroup === "coahuila" ? "active" : ""}`}
                            onClick={() => setHashtagGroup("coahuila")}
                          >
                            Coahuila
                          </button>
                        </div>
                      )}
                    </div>
                    <div className="hashtag-cloud">
                      {(category === "ciberseguridad"
                        ? PATROL_HASHTAGS.ciberseguridad
                        : category === "ciberneticas_mx"
                        ? PATROL_HASHTAGS.ciberneticas_mx
                        : hashtagGroup === "coahuila"
                        ? PATROL_HASHTAGS.coahuila
                        : PATROL_HASHTAGS.poblacional
                      ).map((ht) => {
                        const isHtActive = q.toLowerCase() === ht.query.toLowerCase();
                        return (
                          <button
                            key={ht.tag}
                            type="button"
                            className={`hashtag-pill ${
                              category === "ciberseguridad"
                                ? "hashtag-pill--ciber"
                                : category === "ciberneticas_mx"
                                ? "hashtag-pill--cibermx"
                                : ""
                            } ${isHtActive ? "active" : ""}`}
                            onClick={() => applyTopicQuery(ht.query)}
                            title={`Filtrar notas por ${ht.tag} (${ht.query})`}
                          >
                            {ht.tag}
                          </button>
                        );
                      })}
                    </div>
                  </div>

                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span>Temas detectados</span>
                    </div>
                    {stats.top_topics.length === 0 ? (
                      <p style={{ margin: 0, fontSize: "0.75rem", color: "var(--color-texto-tenue)" }}>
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
                </div>
              )}

              {railTab === "sources" && (
                <div className="rail-scroll">
                  <div className="rail-section">
                    <div className="channel-tabs channel-tabs--9" role="tablist" aria-label="Canal de fuente">
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "all" ? "active" : ""}`}
                        onClick={() => setSourceChannel("all")}
                      >
                        Todas {allActiveSources.length}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "fb" ? "active" : ""}`}
                        onClick={() => setSourceChannel("fb")}
                      >
                        FB {srcFbCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "ig" ? "active" : ""}`}
                        onClick={() => setSourceChannel("ig")}
                      >
                        IG {srcIgCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "x" ? "active" : ""}`}
                        onClick={() => setSourceChannel("x")}
                      >
                        X {srcXCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "tiktok" ? "active" : ""}`}
                        onClick={() => setSourceChannel("tiktok")}
                      >
                        TT {srcTtCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "tg" ? "active" : ""}`}
                        onClick={() => setSourceChannel("tg")}
                      >
                        TG {srcTgCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "yt" ? "active" : ""}`}
                        onClick={() => setSourceChannel("yt")}
                      >
                        YT {srcYtCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "rd" ? "active" : ""}`}
                        onClick={() => setSourceChannel("rd")}
                      >
                        OSINT {srcRdCount}
                      </button>
                      <button
                        type="button"
                        className={`channel-tab ${sourceChannel === "web" ? "active" : ""}`}
                        onClick={() => setSourceChannel("web")}
                      >
                        Web {srcWebCount}
                      </button>
                    </div>
                    <div style={{ display: "flex", gap: 6, marginTop: 6 }}>
                      <input
                        type="search"
                        className="side-filter-input"
                        style={{ flex: 1, marginTop: 0 }}
                        value={sourceQuery}
                        onChange={(e) => setSourceQuery(e.target.value)}
                        placeholder="Filtrar página o fuente..."
                        aria-label="Filtrar fuentes activas"
                      />
                      <button
                        type="button"
                        className="btn btn-outline btn-compact"
                        onClick={() => openSourcesModal("health")}
                        title="Abrir Monitor de Salud de Fuentes RSS y Redes"
                      >
                        <Activity size={12} aria-hidden="true" />
                        <span>Salud</span>
                      </button>
                    </div>
                  </div>
                  {sourceChannel === "tiktok" && srcTtCount === 0 ? (
                    <div className="rail-notice">
                      <strong>Canal TikTok incorporado</strong>
                      <span>0 fuentes RSS configuradas aún. Módulo listo para recibir enlaces o cuentas cuando los indiques.</span>
                    </div>
                  ) : (
                    <div
                      ref={railSourcesParentRef}
                      className="nav-list rail-list-full rail-list-full--virtual"
                    >
                      <div
                        style={{
                          height: `${railSourcesVirtualizer.getTotalSize()}px`,
                          width: "100%",
                          position: "relative",
                        }}
                      >
                        {railSourcesVirtualizer.getVirtualItems().map((vRow) => {
                          const src = filteredRailSources[vRow.index];
                          if (!src) return null;
                          const m = getSourceMedia(src);
                          return (
                            <button
                              key={src.name}
                              type="button"
                              style={{
                                position: "absolute",
                                top: 0,
                                left: 0,
                                width: "100%",
                                height: `${vRow.size}px`,
                                transform: `translateY(${vRow.start}px)`,
                              }}
                              className={`rail-row ${source === src.name ? "active" : ""}`}
                              onClick={() => {
                                setSource(source === src.name ? "" : src.name);
                              }}
                              title={src.url || src.name}
                            >
                              <span className="nav-btn__label">{cleanSourceName(src.name)}</span>
                              <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
                                <MediaIcon media={m} size={10} />
                                <span className="nav-count mono">{src.count}</span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {railTab === "places" && (
                <div className="rail-scroll">
                  <div className="rail-section">
                    <div className="rail-section__head">
                      <span>Regiones de Coahuila</span>
                    </div>
                    <div className="region-pills" role="group" aria-label="Regiones">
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
                        >
                          <span>{reg.region}</span>
                          <span className="mono">{reg.count}</span>
                        </button>
                      ))}
                    </div>
                    <input
                      type="search"
                      className="side-filter-input"
                      value={placeQuery}
                      onChange={(e) => setPlaceQuery(e.target.value)}
                      placeholder="Buscar municipio (38)..."
                      aria-label="Buscar municipio"
                      style={{ marginBottom: 0 }}
                    />
                  </div>
                  <div className="nav-list rail-list-full">
                    {filteredRailPlaces.map((m) => (
                      <button
                        key={m}
                        type="button"
                        className={`rail-row ${place === m ? "active" : ""}`}
                        onClick={() => {
                          setRegion("");
                          setPlace(place === m ? "" : m);
                        }}
                      >
                        <span className="nav-btn__label">{m}</span>
                        <span className="nav-count mono">{placeCountMap[m] || 0}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="rail-shortcuts mono" title="Atajos rápidos de teclado">
                Ctrl+K Paleta · 1-4 Cat · J/K Nav · / Buscar
              </div>
            </aside>
          )}

          <section className="canvas">
            {activeRedAlerts.length > 0 && (() => {
              const topRed = activeRedAlerts[0];
              const fullRed = items.find((x) => x.uid === topRed.uid) || topRed;
              return (
                <div className="red-alert-bar" role="alert" aria-live="assertive">
                  <div className="red-alert-bar__left">
                    <span className="red-alert-bar__pulse" aria-hidden="true" />
                    <span className="red-alert-bar__badge mono">
                      ALERTA INMEDIATA · SCORE 100
                      {activeRedAlerts.length > 1 ? ` (+${activeRedAlerts.length - 1})` : ""}
                    </span>
                    <span className="red-alert-bar__place mono">{fullRed.place || "COAHUILA"}</span>
                    <span className="red-alert-bar__title">{cleanDisplayTitle(fullRed.title)}</span>
                    {fullRed.source && (
                      <span className="red-alert-bar__src">· {fullRed.source}</span>
                    )}
                  </div>
                  <div className="red-alert-bar__actions">
                    <button
                      type="button"
                      className="red-alert-btn red-alert-btn--primary"
                      onClick={() => setDetailItem(fullRed)}
                    >
                      <Eye size={13} aria-hidden="true" />
                      <span>Ver expediente</span>
                    </button>
                    <button
                      type="button"
                      className="red-alert-btn red-alert-btn--wa"
                      onClick={() => {
                        ackRedAlert(fullRed.uid);
                        sendToWhatsAppWithImage(fullRed);
                      }}
                    >
                      <FaWhatsapp size={13} aria-hidden="true" />
                      <span>Enviar WA</span>
                    </button>
                    <button
                      type="button"
                      className="red-alert-btn"
                      onClick={() => playRedAlertSiren()}
                      title="Reproducir tono de alerta inmediata"
                    >
                      <Bell size={13} aria-hidden="true" />
                      <span>Sonar</span>
                    </button>
                    {notifPerm !== "granted" && notifPerm !== "unsupported" && (
                      <button
                        type="button"
                        className="red-alert-btn"
                        onClick={requestDesktopNotifications}
                        title="Activar notificaciones nativas de Windows encima de cualquier ventana"
                      >
                        <Bell size={13} aria-hidden="true" />
                        <span>Activar avisos PC</span>
                      </button>
                    )}
                    <button
                      type="button"
                      className="red-alert-btn"
                      onClick={() => ackRedAlert(fullRed.uid)}
                      title="Marcar aviso como enterado (conserva score 100 en el tablero)"
                    >
                      <Check size={13} aria-hidden="true" />
                      <span>Enterado</span>
                    </button>
                  </div>
                </div>
              );
            })()}
            {!tutorialOpen && notifPromptOpen && notifPerm !== "unsupported" && (
              <div className="notif-prompt-bar" role="region" aria-label="Notificaciones diarias de alertas">
                <div className="notif-prompt-bar__copy">
                  <span className="notif-prompt-bar__icon" aria-hidden="true">
                    <Bell size={13} />
                  </span>
                  <strong>
                    {notifPerm === "denied"
                      ? "Notificaciones bloqueadas en el navegador"
                      : "Notificaciones diarias de alertas"}
                  </strong>
                </div>
                <div className="notif-prompt-bar__actions">
                  <button
                    type="button"
                    className="btn btn-primary btn-compact"
                    onClick={requestDesktopNotifications}
                  >
                    <Bell size={12} aria-hidden="true" />
                    <span>{notifPerm === "granted" ? "Confirmar" : "Activar"}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-outline btn-compact"
                    onClick={markNotifPromptAcked18h}
                  >
                    <span>No</span>
                  </button>
                </div>
              </div>
            )}
            {notice && <div className="banner">{notice}</div>}
            {error && <div className="banner error">{error}</div>}

            <div
              className={`media-deck ${
                category === "ciberseguridad"
                  ? "media-deck--ciber"
                  : category === "ciberneticas_mx"
                  ? "media-deck--cibermx"
                  : category === "poblacional"
                  ? "media-deck--poblacional"
                  : "media-deck--all"
              }`}
            >
              <div className="media-deck__tabs" data-tour="media-deck" role="tablist" aria-label="Separación por medios de origen">
                <button
                  type="button"
                  role="tab"
                  aria-selected={media === ""}
                  className={`media-tab ${media === "" ? "active" : ""}`}
                  onClick={() => selectMedia("")}
                >
                  <span>Todos los medios</span>
                  <span className="media-tab__count mono">{mediaCounts.all ?? stats.with_image}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "social"}
                  className={`media-tab ${media === "social" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "social" ? "" : "social")}
                  title="Todas las redes sociales y OSINT (Facebook, Instagram, X, TikTok, Telegram, YouTube y Reddit/Foros)"
                >
                  <FaShareNodes size={12} aria-hidden="true" />
                  <span>Redes Sociales</span>
                  <span className="media-tab__count mono">{mediaCounts.social ?? 0}</span>
                </button>

                <span className="media-deck__sep" aria-hidden="true" />

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "facebook"}
                  className={`media-tab media-tab--fb ${media === "facebook" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "facebook" ? "" : "facebook")}
                >
                  <FaFacebookF size={12} aria-hidden="true" />
                  <span>Facebook</span>
                  <span className="media-tab__count mono">{mediaCounts.facebook ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "instagram"}
                  className={`media-tab media-tab--ig ${media === "instagram" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "instagram" ? "" : "instagram")}
                >
                  <FaInstagram size={12} aria-hidden="true" />
                  <span>Instagram</span>
                  <span className="media-tab__count mono">{mediaCounts.instagram ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "x"}
                  className={`media-tab media-tab--x ${media === "x" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "x" ? "" : "x")}
                >
                  <FaXTwitter size={12} aria-hidden="true" />
                  <span>X / Twitter</span>
                  <span className="media-tab__count mono">{mediaCounts.x ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "tiktok"}
                  className={`media-tab media-tab--tiktok ${media === "tiktok" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "tiktok" ? "" : "tiktok")}
                  title="Cuentas TikTok de Coahuila, Seguridad y radares #"
                >
                  <FaTiktok size={12} aria-hidden="true" />
                  <span>TikTok</span>
                  {(mediaCounts.tiktok ?? 0) > 0 || srcTtCount > 0 ? (
                    <span className="media-tab__count mono">{mediaCounts.tiktok ?? 0}</span>
                  ) : (
                    <span className="media-tab__ready">Listo</span>
                  )}
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "telegram"}
                  className={`media-tab media-tab--tg ${media === "telegram" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "telegram" ? "" : "telegram")}
                  title="Canales públicos de Telegram (Alertas MX y Ciberseguridad)"
                >
                  <FaTelegram size={12} aria-hidden="true" />
                  <span>Telegram</span>
                  <span className="media-tab__count mono">{mediaCounts.telegram ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "youtube"}
                  className={`media-tab media-tab--yt ${media === "youtube" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "youtube" ? "" : "youtube")}
                  title="Canales de YouTube (TV y medios de Coahuila, Seguridad MX y Ciberseguridad)"
                >
                  <FaYoutube size={12} aria-hidden="true" />
                  <span>YouTube</span>
                  <span className="media-tab__count mono">{mediaCounts.youtube ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "reddit"}
                  className={`media-tab media-tab--rd ${media === "reddit" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "reddit" ? "" : "reddit")}
                  title="Reddit (r/saltillo, Coahuila, estafas) y foros/repositorios OSINT (HIBP, Exploit-DB, 4chan)"
                >
                  <FaRedditAlien size={12} aria-hidden="true" />
                  <span>Reddit / OSINT</span>
                  <span className="media-tab__count mono">{mediaCounts.reddit ?? 0}</span>
                </button>

                <button
                  type="button"
                  role="tab"
                  aria-selected={media === "web"}
                  className={`media-tab media-tab--web ${media === "web" ? "active" : ""}`}
                  onClick={() => selectMedia(media === "web" ? "" : "web")}
                >
                  <FaGlobe size={12} aria-hidden="true" />
                  <span>Sitios Web</span>
                  <span className="media-tab__count mono">{mediaCounts.web ?? 0}</span>
                </button>
              </div>

              <div className="media-deck__right">
                {category !== "ciberseguridad" && category !== "ciberneticas_mx" && (
                  <div className="subaxis-seg" role="group" aria-label="Ámbito poblacional">
                    {[
                      { val: "", label: "Todo" },
                      { val: "Estatal", label: "Estatal" },
                      { val: "Federal", label: "Federal" },
                    ].map((sub) => (
                      <button
                        key={sub.val || "sub_all"}
                        type="button"
                        className={`subaxis-seg__btn ${axis === sub.val ? "active" : ""}`}
                        onClick={() => {
                          if (sub.val) setCategory("poblacional");
                          setAxis(axis === sub.val && sub.val ? "" : sub.val);
                        }}
                      >
                        {sub.label}
                      </button>
                    ))}
                  </div>
                )}
                {category === "ciberseguridad" && (
                  <div className="subaxis-seg" role="group" aria-label="Sub-temas de ciberseguridad">
                    {[
                      { val: "", label: "Todo Ciber" },
                      { val: "hackeo", label: "Hackeos" },
                      { val: "fraude", label: "Fraudes" },
                      { val: "filtración", label: "Filtraciones" },
                      { val: "cibernética", label: "Ciberpolicía" },
                    ].map((sub) => {
                      const isSubActive =
                        sub.val === ""
                          ? !q.trim()
                          : q.trim().toLowerCase() === sub.val.toLowerCase();
                      return (
                        <button
                          key={sub.val || "ciber_all"}
                          type="button"
                          className={`subaxis-seg__btn ${isSubActive ? "active" : ""}`}
                          onClick={() => {
                            if (sub.val === "") {
                              setSearchInput("");
                              setQ("");
                            } else {
                              applyTopicQuery(sub.val);
                            }
                          }}
                        >
                          {sub.label}
                        </button>
                      );
                    })}
                  </div>
                )}
                {category === "ciberneticas_mx" && (
                  <div className="subaxis-seg" role="group" aria-label="Estados y unidades Cibernéticas MX">
                    {[
                      { val: "", label: "Todo MX" },
                      { val: "Chiapas", label: "Chiapas" },
                      { val: "CDMX", label: "CDMX" },
                      { val: "Estado de México", label: "EdoMéx" },
                      { val: "Nuevo León", label: "NL" },
                      { val: "Jalisco", label: "Jalisco" },
                      { val: "Puebla", label: "Puebla" },
                      { val: "Sonora", label: "Sonora" },
                      { val: "San Luis Potosí", label: "SLP" },
                      { val: "CERT-MX", label: "CERT-MX" },
                    ].map((sub) => {
                      const isSubActive =
                        sub.val === ""
                          ? !q.trim()
                          : q.trim().toLowerCase() === sub.val.toLowerCase();
                      return (
                        <button
                          key={sub.val || "cibermx_all"}
                          type="button"
                          className={`subaxis-seg__btn ${isSubActive ? "active" : ""}`}
                          onClick={() => {
                            if (sub.val === "") {
                              setSearchInput("");
                              setQ("");
                            } else {
                              applyTopicQuery(sub.val);
                            }
                          }}
                        >
                          {sub.label}
                        </button>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            <div className="ops-bar-wrap" data-tour="ops-filters">
                  <div className="ops-bar">
                    <div className="ops-kpis" role="group" aria-label="Contadores rápidos">
                      <button
                        type="button"
                        className={`ops-kpi ${activeChips.length === 0 ? "active" : ""}`}
                        onClick={clearAllFilters}
                        title="Restablecer filtros rápidos en la categoría actual"
                      >
                        <span>Notas</span>
                        <strong className="mono">{activeCatTotal}</strong>
                      </button>
                      <button
                        type="button"
                        className={`ops-kpi ops-kpi--crit ${minScore >= 85 ? "active" : ""}`}
                        onClick={() => {
                          if (minScore >= 85 && maxScore === 100) {
                            setMinScore(0);
                            setMaxScore(100);
                          } else {
                            setMinScore(85);
                            setMaxScore(100);
                          }
                        }}
                        title="Filtrar alertas críticas (score 85+) en esta categoría"
                      >
                        <span>Críticas</span>
                        <strong className="mono">{activeCatCrit}</strong>
                      </button>
                      <button
                        type="button"
                        className={`ops-kpi ${scope === "colectivo_masivo" ? "active" : ""}`}
                        onClick={() => setScope((p) => (p === "colectivo_masivo" ? "" : "colectivo_masivo"))}
                        title="Afectación colectiva o masiva (2+ personas)"
                      >
                        <span>Colectivo</span>
                        <strong className="mono">{stats.collective_count || 0}</strong>
                      </button>
                      <button
                        type="button"
                        className={`ops-kpi ${statusFilter === "pending" ? "active" : ""}`}
                        onClick={() => setStatusFilter((p) => (p === "pending" ? "" : "pending"))}
                        title="Notas pendientes de envío a WhatsApp"
                      >
                        <span>Pendientes</span>
                        <strong className="mono">{pendingTotal}</strong>
                      </button>
                      <button
                        type="button"
                        className={`ops-kpi ${statusFilter === "dispatched" ? "active" : ""}`}
                        onClick={() => setStatusFilter((p) => (p === "dispatched" ? "" : "dispatched"))}
                        title="Notas ya enviadas a WhatsApp"
                      >
                        <span>Enviadas</span>
                        <strong className="mono">{stats.dispatched_count || 0}</strong>
                      </button>
                      <span className="ops-showing mono">
                        {visibleItems.length} visibles
                        {refreshing ? " · Actualizando…" : ""}
                      </span>
                    </div>

                    <div className="ops-controls">
                      <select
                        className="ops-select"
                        value={sort}
                        onChange={(e) => setSort(e.target.value)}
                        aria-label="Ordenar notas"
                      >
                        <option value="recent_relevant">Recientes + Relevancia</option>
                        <option value="recent">Más recientes</option>
                        <option value="impact">Mayor score</option>
                        <option value="oldest">Más antiguos</option>
                        <option value="source">Por página</option>
                      </select>

                      <div className="view-switch" role="group" aria-label="Vista">
                        <button
                          type="button"
                          className={`view-switch__btn ${layoutMode === "cards" ? "active" : ""}`}
                          onClick={() => changeLayoutMode("cards")}
                          title="Tarjetas (Alt+V)"
                        >
                          <LayoutGrid size={12} aria-hidden="true" />
                          <span>Tarjetas</span>
                        </button>
                        <button
                          type="button"
                          className={`view-switch__btn ${layoutMode === "table" ? "active" : ""}`}
                          onClick={() => changeLayoutMode("table")}
                          title="Tabla táctica (Alt+V)"
                        >
                          <Table2 size={12} aria-hidden="true" />
                          <span>Tabla</span>
                        </button>
                      </div>

                      <button
                        type="button"
                        className="btn btn-outline btn-compact btn-wa-target"
                        onClick={() => setWaConfigOpen(true)}
                        title={`Destino WhatsApp: ${waConfig.chatName || waConfig.label} (clic para configurar)`}
                      >
                        <FaWhatsapp size={12} aria-hidden="true" />
                        <span>{(waConfig.chatName || waConfig.label || "SSP").slice(0, 14)}</span>
                      </button>

                      <button
                        type="button"
                        className="cmd-icon-btn"
                        onClick={() => loadData(false)}
                        disabled={loading || refreshing}
                        title="Actualizar datos ahora"
                        aria-label="Actualizar datos"
                      >
                        <RefreshCw size={13} className={refreshing ? "spin" : ""} aria-hidden="true" />
                      </button>
                    </div>
                  </div>

                  <div className="filter-ribbon" role="region" aria-label="Filtros organizados de patrullaje">
                    <div className="filter-ribbon__group">
                      <select
                        className="filter-select"
                        aria-label="Filtrar por municipio o región"
                        value={place ? place : region ? `region:${region}` : ""}
                        onChange={(e) => {
                          const v = e.target.value;
                          if (!v) {
                            setPlace("");
                            setRegion("");
                          } else if (v.startsWith("region:")) {
                            setPlace("");
                            setRegion(v.slice(7));
                          } else {
                            setRegion("");
                            setPlace(v);
                          }
                        }}
                      >
                        <option value="">Todos los municipios (38)</option>
                        <optgroup label="Regiones de Coahuila">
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
                            <option key={reg.region} value={`region:${reg.region}`}>
                              Región {reg.region} ({reg.count})
                            </option>
                          ))}
                        </optgroup>
                        <optgroup label="Municipios y Alcance">
                          {["COAHUILA", "CIBERSEGURIDAD", "NACIONAL", ...municipalities].map((m) => (
                            <option key={m} value={m}>
                              {m} ({placeCountMap[m] || 0})
                            </option>
                          ))}
                        </optgroup>
                      </select>

                      <div className="ribbon-seg" role="group" aria-label="Ventana temporal">
                        {[
                          { h: 2, label: "2h" },
                          { h: 6, label: "6h" },
                          { h: 24, label: "24h" },
                          { h: 72, label: "3d" },
                          { h: 0, label: "Todo" },
                        ].map((win) => (
                          <button
                            key={win.h}
                            type="button"
                            className={`ribbon-seg__btn ${hours === win.h ? "active" : ""}`}
                            onClick={() => setHours(win.h)}
                          >
                            {win.label}
                          </button>
                        ))}
                      </div>

                      <select
                        className="filter-select"
                        aria-label="Filtrar por nivel de impacto"
                        value={minScore > 0 ? String(minScore) : ""}
                        onChange={(e) => {
                          const v = Number(e.target.value || 0);
                          setMinScore(v);
                          setMaxScore(100);
                        }}
                      >
                        <option value="">Impacto: Todos</option>
                        <option value="85">Crítico (85+)</option>
                        <option value="68">Alto+ (68+)</option>
                        <option value="45">Medio+ (45+)</option>
                      </select>

                      <select
                        className="filter-select"
                        aria-label="Filtrar por estado de guardia"
                        value={statusFilter}
                        onChange={(e) => setStatusFilter(e.target.value)}
                      >
                        <option value="">Estado: Todas</option>
                        <option value="pending">Pendientes WA</option>
                        <option value="dispatched">Enviadas WA</option>
                        <option value="reviewed">Revisadas</option>
                      </select>
                    </div>

                    <div className="filter-ribbon__group">
                      <button
                        type="button"
                        className={`tactical-toggle ${hideNoise ? "active" : ""}`}
                        onClick={() => setHideNoise((p) => !p)}
                        title="Ocultar notas informativas < 22"
                      >
                        Sin ruido
                      </button>
                      <button
                        type="button"
                        className={`tactical-toggle ${onlyMatched ? "active" : ""}`}
                        onClick={() => setOnlyMatched((p) => !p)}
                        title="Solo notas con alertas temáticas detectadas"
                      >
                        Alertas
                      </button>
                      <button
                        type="button"
                        className={`tactical-toggle ${groupEvents ? "active" : ""}`}
                        onClick={() => setGroupEvents((p) => !p)}
                        title="Agrupar sucesos repetidos (Alt+G)"
                      >
                        Agrupar
                      </button>
                      <button
                        type="button"
                        className={`tactical-toggle ${onlyCorroborated ? "active" : ""}`}
                        onClick={() => setOnlyCorroborated((p) => !p)}
                        title="Mostrar solo sucesos confirmados por 2 o más medios"
                      >
                        ×2+ medios
                      </button>
                      <button
                        type="button"
                        className={`tactical-toggle tactical-toggle--pin ${onlyPinned ? "active" : ""}`}
                        onClick={() => setOnlyPinned((p) => !p)}
                        title="Ver solo notas fijadas en seguimiento de turno"
                      >
                        <Pin size={11} aria-hidden="true" />
                        <span>Fijadas{stats.pinned_count > 0 ? ` (${stats.pinned_count})` : ""}</span>
                      </button>
                      {((stats.watch_terms_count || 0) > 0 || onlyWatch) && (
                        <button
                          type="button"
                          className={`tactical-toggle tactical-toggle--watch ${onlyWatch ? "active" : ""}`}
                          onClick={() => setOnlyWatch((p) => !p)}
                          title="Mostrar solo coincidencias de Vigilancia Especial"
                        >
                          Vigilancia ({stats.watch_terms_count || 0})
                        </button>
                      )}
                      {activeChips.length > 0 && (
                        <button
                          type="button"
                          className="btn-clear-ribbon"
                          onClick={clearAllFilters}
                          title="Quitar todos los filtros activos"
                        >
                          Limpiar ({activeChips.length})
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="ops-hairline" aria-hidden="true">
                    {TIERS.map((tier) => {
                      const cnt = stats.tier_counts?.[tier.key] || 0;
                      const pct = stats.total > 0 ? Math.max(cnt > 0 ? 2 : 0, (cnt / stats.total) * 100) : 0;
                      if (pct <= 0) return null;
                      return (
                        <span
                          key={tier.key}
                          className={`severity-bar__seg ${tier.cls}`}
                          style={{ width: `${pct}%` }}
                          title={`${tier.label}: ${cnt}`}
                        />
                      );
                    })}
                  </div>
                </div>

                <div className="canvas-body" data-tour="feed-canvas">
                  {activeChips.length > 0 && (
                  <div className="active-filters">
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
                        Limpiar todo
                      </button>
                    </div>
                  </div>
                )}

                {loading ? (
                  <div className="skeleton-grid" aria-label="Cargando notas de patrullaje">
                    {Array.from({ length: 8 }).map((_, skIdx) => (
                      <div key={skIdx} className="skeleton-card">
                        <div className="skeleton-card__media" />
                        <div className="skeleton-card__body">
                          <div className="skeleton-line skeleton-line--sm" />
                          <div className="skeleton-line skeleton-line--lg" />
                          <div className="skeleton-line skeleton-line--md" />
                          <div className="skeleton-line skeleton-line--sm" />
                        </div>
                      </div>
                    ))}
                  </div>
                ) : visibleItems.length === 0 ? (
                  media === "tiktok" && srcTtCount === 0 ? (
                    <div className="channel-ready-card">
                      <div className="channel-ready-card__icon" aria-hidden="true">
                        <FaTiktok size={24} />
                      </div>
                      <span className="channel-ready-card__badge">Canal incorporado · Sin feeds RSS todavía</span>
                      <h3 className="channel-ready-card__title">Canal TikTok listo para monitoreo</h3>
                      <p className="channel-ready-card__desc">
                        La clasificación automática (Poblacional y Ciberseguridad), la caché visual y el despacho a WhatsApp ya están preparados para TikTok. En cuanto compartas las cuentas o enlaces RSS, comenzarán a reflejarse aquí en tiempo real.
                      </p>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => setMedia("")}
                      >
                        Volver a todos los medios
                      </button>
                    </div>
                  ) : (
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
                  )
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
                        {displayedItems.map((item) => {
                          const prio = priorityInfo(item.score);
                          const imgSrc = itemMediaUrl(item.uid);
                          const cleanTitle = cleanDisplayTitle(item.title);
                          const ts = item.published_at || item.published || item.created_at;
                          const itemPlace = item.place || "COAHUILA";
                          const itemAxis = item.axis || "Estatal";
                          const corroCount = item.corroborated_count || 1;
                          const isReviewed = item.status === "reviewed";
                          const bd = item.breakdown || {};
                          return (
                            <tr key={item.uid} className={`${prio.rowCls} ${isReviewed ? "row--reviewed" : ""}`}>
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
                                        : itemAxis === "Cibernéticas MX"
                                        ? "kicker-btn--cibermx"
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
                                    style={{ textAlign: "left", display: "inline-flex", alignItems: "center", gap: 5 }}
                                    onClick={() => setSource(source === item.source ? "" : item.source)}
                                  >
                                    <MediaIcon media={inferItemMedia(item)} size={10} />
                                    <span>{cleanSourceName(item.source)}</span>
                                  </button>
                                  <span className="time-abs mono">{formatRelative(ts)} · {formatDate(ts)}</span>
                                </div>
                              </td>
                              <td>
                                <div className="card-foot-actions">
                                  <button
                                    type="button"
                                    className={`btn card-icon-btn ${item.pinned ? "is-pinned" : ""}`}
                                    onClick={() => toggleItemPin(item.uid, !!item.pinned)}
                                    title={item.pinned ? "Quitar fijado" : "Fijar en seguimiento"}
                                    aria-label={item.pinned ? "Desfijar nota" : "Fijar nota"}
                                  >
                                    <Pin size={13} aria-hidden="true" />
                                  </button>
                                  <button
                                    type="button"
                                    className={`btn card-icon-btn ${isReviewed ? "is-reviewed" : ""}`}
                                    onClick={() => markItemStatus(item.uid, isReviewed ? "detected" : "reviewed")}
                                    title={isReviewed ? "Revisada (clic para desmarcar)" : "Marcar nota como revisada"}
                                    aria-label={isReviewed ? "Desmarcar revisada" : "Marcar revisada"}
                                  >
                                    <CheckCircle2 size={13} aria-hidden="true" />
                                  </button>
                                  <button
                                    type="button"
                                    className="btn btn-outline btn-compact"
                                    onClick={() => setDetailItem(item)}
                                    title="Abrir expediente completo"
                                  >
                                    <Eye size={12} aria-hidden="true" />
                                    <span>Expediente</span>
                                  </button>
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
                  <div className={`feed-grid feed-grid--pro ${refreshing ? "feed-grid--syncing" : ""}`}>
                    {displayedItems.map((item, idx) => (
                      <NewsCard
                        key={item.uid}
                        item={item}
                        idx={idx}
                        isFocused={focusedIdx === idx}
                        isExpanded={!!expandedClusters[item.uid]}
                        isCopiedFoto={quickCopiedId === `foto_${item.uid}`}
                        isCopiedTxt={quickCopiedId === `txt_${item.uid}`}
                        activeQueryLower={q.toLowerCase()}
                        waLabel={waConfig.label}
                        onOpenDetail={handleCardOpenDetail}
                        onSelectPlace={handleCardPlace}
                        onSelectSource={handleCardSource}
                        onSelectCategory={handleCardCategory}
                        onSelectAxis={handleCardAxis}
                        onSelectScope={handleCardScope}
                        onToggleCluster={handleCardToggleCluster}
                        onApplyTopicQuery={applyTopicQuery}
                        onToggleReview={handleCardToggleReview}
                        onTogglePin={toggleItemPin}
                        onOpenFicha={handleCardOpenFicha}
                        onCopyImage={handleCardCopyImage}
                        onCopyText={handleCardCopyText}
                        onSendWa={handleCardSendWa}
                      />
                    ))}
                  </div>
                )}
                {!loading && displayedItems.length < visibleItems.length && (
                  <div ref={loadMoreRef} className="load-more-bar">
                    <span className="load-more-bar__info mono">
                      Mostrando {displayedItems.length} de {visibleItems.length} sucesos
                    </span>
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => setRenderLimit((prev) => prev + 24)}
                    >
                      Cargar más notas (+{Math.min(24, visibleItems.length - displayedItems.length)})
                    </button>
                  </div>
                )}
                {!loading &&
                  displayedItems.length >= visibleItems.length &&
                  items.length >= fetchLimit &&
                  fetchLimit < 240 && (
                    <div className="load-more-bar">
                      <span className="load-more-bar__info mono">
                        Mostrando {visibleItems.length} sucesos recientes (carga rápida)
                      </span>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => setFetchLimit(240)}
                      >
                        Cargar historial ampliado (hasta 240)
                      </button>
                    </div>
                  )}
                </div>
          </section>
        </div>
      </main>

      <footer className="pie" aria-label="Pie de página institucional">
        <div className="pie__contenedor">
          <div className="pie__grid">
            <div className="pie__col pie__col--brand">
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
                  SIPAC · Centro de Monitoreo y Patrullaje Cibernético para los 38 municipios de Coahuila.
                  Retención automática de evidencias ({keepDays} días · {cacheFiles} archivos en caché).
                </p>
              </div>
            </div>

            <div className="pie__col">
              <div className="pie__col-title">Estado del Centro de Monitoreo</div>
              <div className="pie__status-list">
                <div className="pie__status-row">
                  <span className="pie__status-label">
                    <Server size={12} aria-hidden="true" />
                    <span>Motor RSSHub Local</span>
                  </span>
                  <span className={`pie__status-pill ${stats.rsshub?.ok ? "ok" : "err"}`}>
                    <span className={`scan-dot ${stats.rsshub?.ok ? "" : "err"}`} />
                    <span>{stats.rsshub?.ok ? `En línea :${rssPort}` : "Sin conexión"}</span>
                  </span>
                </div>

                <div className="pie__status-row">
                  <span className="pie__status-label">
                    <Cpu size={12} aria-hidden="true" />
                    <span>Evaluación multicriterio</span>
                  </span>
                  <span className={`pie__status-pill ${stats.ai?.ok ? "ok" : ""}`}>
                    {stats.ai?.ok ? "IA + Reglas Locales" : "Reglas Coahuila"}
                  </span>
                </div>

                <div className="pie__status-row">
                  <span className="pie__status-label">
                    <Activity size={12} aria-hidden="true" />
                    <span>Fuentes monitoreadas</span>
                  </span>
                  <button
                    type="button"
                    className="pie__link-btn mono"
                    onClick={() => openSourcesModal("health")}
                  >
                    {allActiveSources.length} activas · Salud ↗
                  </button>
                </div>

                <div className="pie__status-row">
                  <span className="pie__status-label">
                    <ShieldCheck size={12} aria-hidden="true" />
                    <span>Escudo del panel</span>
                  </span>
                  <button
                    type="button"
                    className="pie__link-btn"
                    onClick={openSecurityModal}
                  >
                    Ver bitácora ↗
                  </button>
                </div>
              </div>
            </div>

            <div className="pie__col">
              <div className="pie__col-title">Accesos y Atajos de Guardia</div>
              <div className="pie__nav-links">
                <button
                  type="button"
                  className="pie__link-btn"
                  onClick={() => {
                    selectCategory("poblacional");
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                >
                  Poblacional
                </button>
                <button
                  type="button"
                  className="pie__link-btn"
                  onClick={() => {
                    selectCategory("ciberseguridad");
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                >
                  Ciberseguridad
                </button>
                <button
                  type="button"
                  className="pie__link-btn"
                  onClick={() => {
                    selectCategory("ciberneticas_mx");
                    window.scrollTo({ top: 0, behavior: "smooth" });
                  }}
                >
                  Cibernéticas MX
                </button>
                <button type="button" className="pie__link-btn" onClick={openWatchModal}>
                  Vigilancia Especial
                </button>
                <button type="button" className="pie__link-btn" onClick={() => setVideowallOpen(true)}>
                  Monitor C4
                </button>
                <button type="button" className="pie__link-btn" onClick={openTutorialModal}>
                  Guía interactiva
                </button>
                <button
                  type="button"
                  className="pie__link-btn pie__link-btn--top"
                  onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
                >
                  <ArrowUp size={11} aria-hidden="true" />
                  <span>Subir</span>
                </button>
              </div>
              <div className="pie__shortcuts" aria-label="Atajos de teclado">
                <span><kbd className="pie__kbd">/</kbd> Buscar</span>
                <span><kbd className="pie__kbd">1–4</kbd> Ejes</span>
                <span><kbd className="pie__kbd">J/K</kbd> Tarjetas</span>
                <span><kbd className="pie__kbd">E</kbd> Expediente</span>
                <span><kbd className="pie__kbd">R</kbd> Revisada</span>
                <span><kbd className="pie__kbd">P</kbd> Fijar</span>
                <span><kbd className="pie__kbd">B</kbd> Parte</span>
                <span><kbd className="pie__kbd">Alt+D</kbd> Tema</span>
              </div>
            </div>
          </div>

          <div className="pie__bottom">
            <span>
              Secretaría de Seguridad Pública del Estado de Coahuila de Zaragoza · Uso Institucional
            </span>
            <span className="pie__bottom-right mono">
              <span className="pie__live-dot" aria-hidden="true" />
              <span>Monitoreo continuo · 38 municipios · SIPAC v3.1</span>
            </span>
          </div>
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

      <Suspense fallback={null}>
        <ExpedienteDrawer
          item={detailItem}
          items={visibleItems}
          onClose={() => setDetailItem(null)}
          onSelectItem={setDetailItem}
          onMarkStatus={markItemStatus}
          onTogglePin={toggleItemPin}
          onAdjustScore={adjustItemScore}
          onReevaluate={reevaluateItem}
          onSaveNote={saveItemNote}
          onCopyImage={copyImageForWhatsApp}
          onCopyText={copyTextForWhatsApp}
          onSendWa={sendToWhatsAppWithImage}
          onFilterPlace={(p) => {
            setRegion("");
            setPlace(p);
            setDetailItem(null);
          }}
          onFilterSource={(s) => {
            setSource(s);
            setDetailItem(null);
          }}
          onFilterTopic={(t) => {
            applyTopicQuery(t);
            setDetailItem(null);
          }}
          buildWhatsAppLine={buildWhatsAppLine}
          itemMediaUrl={itemMediaUrl}
          itemPngUrl={itemPngUrl}
          proxyFallbackUrl={proxyFallbackUrl}
          safeExternalUrl={safeExternalUrl}
          cleanSourceName={cleanSourceName}
          stripEmojis={stripEmojis}
          formatDate={formatDate}
          formatRelative={formatRelative}
          priorityInfo={priorityInfo}
        axisTagClass={axisTagClass}
        scopeTagClass={scopeTagClass}
        inferItemMedia={inferItemMedia}
        MediaIcon={MediaIcon}
        BREAKDOWN_META={BREAKDOWN_META}
        writeTextUniversal={writeTextUniversal}
        waLabel={waConfig.label}
      />
      </Suspense>

      {waConfigOpen && (
        <div className="modal-backdrop" onClick={() => setWaConfigOpen(false)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="Policía Cibernética"
                  className="modal-head__logo"
                />
                <div>
                  <h2>
                    {configTab === "alerts"
                      ? "Alertas Inmediatas — Bot de Telegram / Webhook"
                      : `Destino WhatsApp — ${waConfig.chatName || "CIBERNETICA SSP 2025"}`}
                  </h2>
                  <div className="ficha-sub">
                    {configTab === "alerts"
                      ? "Envío automático al celular aunque el navegador esté cerrado (Score 100 y Vigilancia)"
                      : "Configuración compartida para envío con imagen y ficha"}
                  </div>
                </div>
              </div>
              <button
                type="button"
                className="btn btn-outline"
                onClick={() => setWaConfigOpen(false)}
              >
                Cerrar
              </button>
            </div>

            <div className="sug-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={configTab === "whatsapp"}
                className={`sug-tab ${configTab === "whatsapp" ? "active" : ""}`}
                onClick={() => setConfigTab("whatsapp")}
              >
                <FaWhatsapp size={13} aria-hidden="true" />
                <span>WhatsApp ({waConfig.chatName || "CIBERNETICA SSP 2025"})</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={configTab === "alerts"}
                className={`sug-tab ${configTab === "alerts" ? "active" : ""}`}
                onClick={() => {
                  setConfigTab("alerts");
                  loadAlertChannels();
                }}
              >
                <FaTelegram size={13} aria-hidden="true" />
                <span>Telegram / Webhook (Alertas 100 + Vigilancia)</span>
              </button>
            </div>

            {configTab === "whatsapp" ? (
              <>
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
              </>
            ) : (
              <>
                <div className="modal-body">
                  {alertCfgFeedback && (
                    <div className={`sug-feedback sug-feedback--${alertCfgFeedback.type}`} role="status">
                      {alertCfgFeedback.text}
                    </div>
                  )}

                  <div className="alert-cfg-status">
                    <span className={`health-badge ${alertCfg?.telegram_configured ? "health-badge--activa" : "health-badge--sin_actividad"}`}>
                      Telegram: {alertCfg?.telegram_configured ? `Activo (${alertCfg.telegram_token_masked})` : "Sin configurar"}
                    </span>
                    <span className={`health-badge ${alertCfg?.webhook_configured ? "health-badge--activa" : "health-badge--sin_actividad"}`}>
                      Webhook: {alertCfg?.webhook_configured ? `Activo (${alertCfg.webhook_kind})` : "Sin configurar"}
                    </span>
                  </div>

                  <div className="alert-cfg-checks">
                    <label className="alert-cfg-check">
                      <input
                        type="checkbox"
                        checked={Boolean(alertForm.enabled)}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, enabled: e.target.checked }))
                        }
                      />
                      <span>Activar envío automático externo</span>
                    </label>
                    <label className="alert-cfg-check">
                      <input
                        type="checkbox"
                        checked={Boolean(alertForm.notify_score_100)}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, notify_score_100: e.target.checked }))
                        }
                      />
                      <span>Alertas Score 100 (tiroteo, balacera, amenaza escolar)</span>
                    </label>
                    <label className="alert-cfg-check">
                      <input
                        type="checkbox"
                        checked={Boolean(alertForm.notify_watch)}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, notify_watch: e.target.checked }))
                        }
                      />
                      <span>Coincidencias de Vigilancia Especial</span>
                    </label>
                  </div>

                  <div className="alert-cfg-grid">
                    <div className="ficha-block">
                      <div className="ficha-label">
                        <span>Token del Bot de Telegram (@BotFather)</span>
                        {alertCfg?.telegram_configured && (
                          <button
                            type="button"
                            className="btn-link-danger"
                            onClick={() => saveAlertChannelsConfig({ clear_telegram: true })}
                            disabled={alertCfgSaving}
                          >
                            Quitar Telegram
                          </button>
                        )}
                      </div>
                      <input
                        type="password"
                        className="input mono"
                        value={alertForm.telegram_bot_token}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, telegram_bot_token: e.target.value }))
                        }
                        placeholder={
                          alertCfg?.telegram_configured
                            ? `${alertCfg.telegram_token_masked} (vacío = conservar actual)`
                            : "123456789:AAH..."
                        }
                      />
                    </div>

                    <div className="ficha-block">
                      <div className="ficha-label">
                        <span>Chat ID o Grupo de Telegram</span>
                      </div>
                      <input
                        type="text"
                        className="input mono"
                        value={alertForm.telegram_chat_id}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, telegram_chat_id: e.target.value }))
                        }
                        placeholder="Ej. -1001234567890 o ID numérico"
                      />
                    </div>

                    <div className="ficha-block">
                      <div className="ficha-label">
                        <span>Webhook URL (Discord, Microsoft Teams o Genérico HTTPS)</span>
                        {alertCfg?.webhook_configured && (
                          <button
                            type="button"
                            className="btn-link-danger"
                            onClick={() => saveAlertChannelsConfig({ clear_webhook: true })}
                            disabled={alertCfgSaving}
                          >
                            Quitar Webhook
                          </button>
                        )}
                      </div>
                      <input
                        type="url"
                        className="input mono"
                        value={alertForm.webhook_url}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, webhook_url: e.target.value }))
                        }
                        placeholder={
                          alertCfg?.webhook_configured
                            ? `${alertCfg.webhook_url_masked} (vacío = conservar)`
                            : "https://discord.com/api/webhooks/..."
                        }
                      />
                    </div>

                    <div className="ficha-block">
                      <div className="ficha-label">
                        <span>Formato de Webhook</span>
                      </div>
                      <select
                        className="input"
                        value={alertForm.webhook_kind}
                        onChange={(e) =>
                          setAlertForm((p) => ({ ...p, webhook_kind: e.target.value }))
                        }
                      >
                        <option value="auto">Auto-detectar por dominio</option>
                        <option value="discord">Discord</option>
                        <option value="teams">Microsoft Teams</option>
                        <option value="generic">JSON genérico (n8n / Slack / custom)</option>
                      </select>
                    </div>
                  </div>
                </div>

                <div className="modal-foot" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-outline"
                    onClick={testAlertChannelsConfig}
                    disabled={alertCfgTesting || alertCfgSaving}
                  >
                    <Bell size={13} aria-hidden="true" />
                    <span>{alertCfgTesting ? "Enviando prueba..." : "Enviar alerta de prueba"}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => saveAlertChannelsConfig()}
                    disabled={alertCfgSaving}
                  >
                    <span>{alertCfgSaving ? "Guardando..." : "Guardar canales"}</span>
                  </button>
                </div>
              </>
            )}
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

      {sourcesModalOpen && (
        <div className="modal-backdrop" onClick={() => setSourcesModalOpen(false)}>
          <div className="modal modal--wide modal--sources" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="SIPAC Fuentes"
                  className="modal-head__logo"
                />
                <div>
                  <h2>Sugerir o Añadir Páginas, Grupos y Cuentas</h2>
                  <div className="ficha-sub">
                    Colaboración en red local · Las propuestas se guardan para revisión e integración directa a SIPAC
                  </div>
                </div>
              </div>
              <button
                type="button"
                className="btn btn-outline btn-compact"
                onClick={() => setSourcesModalOpen(false)}
              >
                Cerrar
              </button>
            </div>

            <div className="sug-tabs" role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={sourcesTab === "suggest"}
                className={`sug-tab ${sourcesTab === "suggest" ? "active" : ""}`}
                onClick={() => setSourcesTab("suggest")}
              >
                <PlusCircle size={14} aria-hidden="true" />
                <span>Sugerir página o grupo</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={sourcesTab === "inbox"}
                className={`sug-tab ${sourcesTab === "inbox" ? "active" : ""}`}
                onClick={() => {
                  setSourcesTab("inbox");
                  loadSuggestedSources(suggestedFilter);
                }}
              >
                <FileText size={14} aria-hidden="true" />
                <span>Buzón guardado</span>
                <span className="sug-tab__count mono">{suggestedCounts.pendiente || 0}</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={sourcesTab === "health"}
                className={`sug-tab ${sourcesTab === "health" ? "active" : ""}`}
                onClick={() => {
                  setSourcesTab("health");
                  loadSourceHealth();
                }}
              >
                <Activity size={14} aria-hidden="true" />
                <span>Salud de fuentes</span>
                {healthData?.summary?.error > 0 && (
                  <span className="sug-tab__count sug-tab__count--err mono">
                    {healthData.summary.error}
                  </span>
                )}
              </button>
            </div>

            <div className="modal-body">
              {sugFeedback && (
                <div className={`sug-feedback sug-feedback--${sugFeedback.type}`} role="status">
                  {sugFeedback.text}
                </div>
              )}

              {sourcesTab === "health" ? (
                <div className="health-panel">
                  {healthFeedback && (
                    <div className={`sug-feedback sug-feedback--${healthFeedback.type}`} role="status">
                      {healthFeedback.text}
                    </div>
                  )}

                  <div className="health-kpis">
                    <div className="health-kpi">
                      <span>Total fuentes</span>
                      <strong className="mono">{healthData?.summary?.total ?? 0}</strong>
                    </div>
                    <div className="health-kpi health-kpi--ok">
                      <span>Activas</span>
                      <strong className="mono">{healthData?.summary?.activa ?? 0}</strong>
                    </div>
                    <div className="health-kpi health-kpi--idle">
                      <span>Sin actividad</span>
                      <strong className="mono">{healthData?.summary?.sin_actividad ?? 0}</strong>
                    </div>
                    <div className="health-kpi health-kpi--err">
                      <span>Con error</span>
                      <strong className="mono">{healthData?.summary?.error ?? 0}</strong>
                    </div>
                  </div>

                  <div className="health-filters">
                    <select
                      className="filter-select"
                      value={healthStatusFilter}
                      onChange={(e) => setHealthStatusFilter(e.target.value)}
                      aria-label="Filtrar por estado de salud"
                    >
                      <option value="all">Estado: Todas</option>
                      <option value="error">Con error ({healthData?.summary?.error ?? 0})</option>
                      <option value="sin_actividad">Sin actividad ({healthData?.summary?.sin_actividad ?? 0})</option>
                      <option value="activa">Activas ({healthData?.summary?.activa ?? 0})</option>
                    </select>

                    <select
                      className="filter-select"
                      value={healthChannelFilter}
                      onChange={(e) => setHealthChannelFilter(e.target.value)}
                      aria-label="Filtrar por plataforma"
                    >
                      <option value="all">Canal: Todos</option>
                      <option value="facebook">Facebook</option>
                      <option value="tiktok">TikTok</option>
                      <option value="instagram">Instagram</option>
                      <option value="x">X / Twitter</option>
                      <option value="telegram">Telegram</option>
                      <option value="youtube">YouTube</option>
                      <option value="reddit">Reddit / OSINT</option>
                      <option value="web">Web RSS</option>
                    </select>

                    <input
                      type="search"
                      className="sug-input"
                      style={{ flex: "1 1 180px", minHeight: 30 }}
                      placeholder="Buscar fuente por nombre o error..."
                      value={healthQuery}
                      onChange={(e) => setHealthQuery(e.target.value)}
                    />

                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      onClick={loadSourceHealth}
                      disabled={healthLoading}
                    >
                      <RefreshCw size={12} className={healthLoading ? "spin" : ""} aria-hidden="true" />
                      <span>Actualizar</span>
                    </button>

                    {healthData?.is_admin && (
                      <button
                        type="button"
                        className="btn btn-danger-outline btn-compact"
                        onClick={() => handleDisableSources({ minConsecutiveErrors: 5 })}
                        disabled={
                          Boolean(healthDisabling) ||
                          !(healthData?.summary?.chronic_error_count > 0)
                        }
                        title="Desactivar en config.yaml las fuentes con 5 o más errores consecutivos"
                      >
                        <Trash2 size={12} aria-hidden="true" />
                        <span>
                          {healthDisabling === "bulk"
                            ? "Depurando..."
                            : `Desactivar crónicas 5+ (${healthData?.summary?.chronic_error_count ?? 0})`}
                        </span>
                      </button>
                    )}
                  </div>

                  {healthLoading && !healthData ? (
                    <div className="sug-empty">Analizando telemetría de fuentes...</div>
                  ) : (
                    <div ref={healthListParentRef} className="health-list">
                      <div
                        style={{
                          height: `${healthListVirtualizer.getTotalSize()}px`,
                          width: "100%",
                          position: "relative",
                        }}
                      >
                        {healthListVirtualizer.getVirtualItems().map((vRow) => {
                          const r = filteredHealthItems[vRow.index];
                          if (!r) return null;
                          return (
                            <div
                              key={r.name}
                              style={{
                                position: "absolute",
                                top: 0,
                                left: 0,
                                width: "100%",
                                height: `${vRow.size - 6}px`,
                                transform: `translateY(${vRow.start}px)`,
                              }}
                              className={`health-row health-row--${r.health_state}`}
                            >
                              <div className="health-row__main">
                                <span className={`health-dot health-dot--${r.health_state}`} />
                                <MediaIcon media={r.channel || "web"} size={11} />
                                <div className="health-row__copy">
                                  <div className="health-row__name">{r.name}</div>
                                  <div className="health-row__meta mono">
                                    {r.items_24h} en 24h · {r.total_items} en 10d
                                    {r.last_checked_at ? ` · rev ${formatRelative(r.last_checked_at)}` : ""}
                                    {r.last_error ? ` · ${r.last_error} (×${r.consecutive_errors})` : ""}
                                  </div>
                                </div>
                              </div>
                              <div className="health-row__actions">
                                <span className={`health-badge health-badge--${r.health_state}`}>
                                  {r.health_state === "activa"
                                    ? "Activa"
                                    : r.health_state === "error"
                                    ? "Error"
                                    : "Sin notas"}
                                </span>
                                {healthData?.is_admin && r.kind === "rss" && (
                                  <>
                                    <button
                                      type="button"
                                      className="btn btn-outline btn-compact"
                                      disabled={healthProbingName === r.name || Boolean(healthDisabling)}
                                      onClick={() => handleProbeSource(r.name)}
                                      title="Probar conectividad RSS en vivo"
                                    >
                                      {healthProbingName === r.name ? "..." : "Probar"}
                                    </button>
                                    {r.health_state === "error" && (
                                      <button
                                        type="button"
                                        className="btn btn-danger-outline btn-compact"
                                        disabled={Boolean(healthDisabling)}
                                        onClick={() => handleDisableSources({ sourceName: r.name })}
                                        title="Desactivar esta fuente en config.yaml"
                                      >
                                        {healthDisabling === r.name ? "..." : "Desactivar"}
                                      </button>
                                    )}
                                  </>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              ) : sourcesTab === "suggest" ? (
                <form className="sug-form" onSubmit={handleSugSubmit}>
                  <div className="sug-field sug-field--full">
                    <label className="detail-label" htmlFor="sug-url">
                      Enlace de la página, grupo o perfil *
                    </label>
                    <input
                      id="sug-url"
                      type="text"
                      className="sug-input"
                      placeholder="https://www.tiktok.com/@cuenta o https://www.facebook.com/groups/..."
                      value={sugForm.url}
                      onChange={(e) => handleSugUrlChange(e.target.value)}
                      required
                    />
                    {(() => {
                      const prev = detectSourceUrlPreview(sugForm.url);
                      if (!prev) return null;
                      return (
                        <div className="sug-detect-bar">
                          <span className="sug-detect-badge">{prev.label}</span>
                          <span>{prev.hint}</span>
                        </div>
                      );
                    })()}
                  </div>

                  <div className="sug-form-grid">
                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-type">
                        Tipo de fuente
                      </label>
                      <select
                        id="sug-type"
                        className="sug-input"
                        value={sugForm.source_type}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, source_type: e.target.value }))
                        }
                      >
                        <option value="pagina">Página (Facebook / Portal)</option>
                        <option value="grupo">Grupo (Facebook / Reddit)</option>
                        <option value="perfil">Perfil (TikTok / Instagram / X)</option>
                        <option value="canal">Canal (YouTube / Telegram)</option>
                        <option value="sitio">Sitio Web / RSS</option>
                      </select>
                    </div>

                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-cat">
                        Categoría en SIPAC
                      </label>
                      <select
                        id="sug-cat"
                        className="sug-input"
                        value={sugForm.category}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, category: e.target.value }))
                        }
                      >
                        <option value="poblacional">Poblacional (Coahuila / Seguridad)</option>
                        <option value="ciberseguridad">Ciberseguridad (Fraudes / Ciber)</option>
                        <option value="ciberneticas_mx">Cibernéticas MX (Otros estados)</option>
                      </select>
                    </div>

                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-name">
                        Nombre corto (opcional)
                      </label>
                      <input
                        id="sug-name"
                        type="text"
                        className="sug-input"
                        placeholder="Ej. Noticias Piedras Negras Alerta"
                        value={sugForm.name}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, name: e.target.value }))
                        }
                      />
                    </div>

                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-muni">
                        Municipio / Región (opcional)
                      </label>
                      <select
                        id="sug-muni"
                        className="sug-input"
                        value={sugForm.municipality}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, municipality: e.target.value }))
                        }
                      >
                        <option value="">General / Todo Coahuila</option>
                        {ALL_COAHUILA_MUNICIPALITIES.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                      </select>
                    </div>

                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-by">
                        Compañero / Guardia que sugiere
                      </label>
                      <input
                        id="sug-by"
                        type="text"
                        className="sug-input"
                        placeholder="Tu nombre o turno (ej. Guardia A)"
                        value={sugForm.submitted_by}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, submitted_by: e.target.value }))
                        }
                      />
                    </div>

                    <div className="sug-field">
                      <label className="detail-label" htmlFor="sug-notes">
                        Nota / motivo (opcional)
                      </label>
                      <input
                        id="sug-notes"
                        type="text"
                        className="sug-input"
                        placeholder="Ej. Sube denuncias de fraudes en Saltillo"
                        value={sugForm.notes}
                        onChange={(e) =>
                          setSugForm((prev) => ({ ...prev, notes: e.target.value }))
                        }
                      />
                    </div>
                  </div>

                  <div className="sug-form__foot">
                    <span className="sug-helper-note">
                      Si el enlace ya existe en SIPAC o en el buzón, el sistema te avisará para evitar duplicados.
                    </span>
                    <button
                      type="submit"
                      className="btn btn-primary"
                      disabled={sugSubmitting}
                    >
                      <PlusCircle size={14} aria-hidden="true" />
                      <span>{sugSubmitting ? "Guardando..." : "Guardar en buzón"}</span>
                    </button>
                  </div>
                </form>
              ) : (
                <div className="sug-inbox">
                  <div className="sug-inbox__bar">
                    <div className="ribbon-seg" role="group" aria-label="Filtrar propuestas">
                      {[
                        { id: "pendiente", label: `Pendientes (${suggestedCounts.pendiente || 0})` },
                        { id: "agregada", label: `Agregadas (${suggestedCounts.agregada || 0})` },
                        { id: "descartada", label: `Descartadas (${suggestedCounts.descartada || 0})` },
                        { id: "", label: `Todas (${suggestedCounts.total || 0})` },
                      ].map((f) => (
                        <button
                          key={f.id || "all"}
                          type="button"
                          className={`ribbon-seg__btn ${suggestedFilter === f.id ? "active" : ""}`}
                          onClick={() => {
                            setSuggestedFilter(f.id);
                            loadSuggestedSources(f.id);
                          }}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>

                    <button
                      type="button"
                      className="btn btn-outline btn-compact"
                      disabled={suggestedList.length === 0}
                      onClick={async () => {
                        const yamlAll = suggestedList
                          .map((it) => it.yaml_snippet)
                          .filter(Boolean)
                          .join("\n");
                        if (!yamlAll) return;
                        await writeTextUniversal(yamlAll);
                        setSugFeedback({
                          type: "ok",
                          text: `Copiado bloque YAML de ${suggestedList.length} fuente(s).`,
                        });
                      }}
                    >
                      <Copy size={13} aria-hidden="true" />
                      <span>Copiar YAML visibles</span>
                    </button>
                  </div>

                  {!suggestedIsAdmin && (
                    <div className="sug-lan-banner">
                      Modo colaborador (Red Local): tu propuesta queda guardada para que el administrador del equipo principal la integre al monitoreo.
                    </div>
                  )}

                  {suggestedLoading ? (
                    <div className="sug-empty">Cargando buzón de fuentes...</div>
                  ) : suggestedList.length === 0 ? (
                    <div className="sug-empty">
                      No hay fuentes en esta bandeja. Usa la pestaña "Sugerir página o grupo" para agregar una.
                    </div>
                  ) : (
                    <div className="sug-list">
                      {suggestedList.map((it) => {
                        const busy = sugActionBusyId === it.id;
                        return (
                          <div key={it.id} className="sug-item">
                            <div className="sug-item__top">
                              <div className="sug-item__title-wrap">
                                <span className={`media-icon media-icon--${it.platform || "web"}`}>
                                  {(it.platform || "W").slice(0, 2).toUpperCase()}
                                </span>
                                <strong className="sug-item__title">{it.name}</strong>
                                <span className="sug-type-pill">{it.source_type || "pagina"}</span>
                                {it.municipality && (
                                  <span className="sug-muni-pill">{it.municipality}</span>
                                )}
                              </div>
                              <span className={`sug-status sug-status--${it.status}`}>
                                {it.status}
                              </span>
                            </div>

                            <div className="sug-item__links">
                              <a
                                href={safeExternalUrl(it.url)}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="sug-item__url"
                              >
                                <span>{it.url}</span>
                                <ExternalLink size={11} aria-hidden="true" />
                              </a>
                              {it.rss_url && it.rss_url !== it.url && (
                                <div className="sug-item__rss mono">RSS: {it.rss_url}</div>
                              )}
                            </div>

                            {it.notes && <div className="sug-item__notes">{it.notes}</div>}

                            <div className="sug-item__foot">
                              <span className="sug-item__meta">
                                Sugirió: <strong>{it.submitted_by || "Equipo"}</strong> ·{" "}
                                {formatDate(it.created_at)}
                              </span>
                              <div className="sug-item__actions">
                                <button
                                  type="button"
                                  className="btn btn-outline btn-compact"
                                  disabled={busy}
                                  onClick={async () => {
                                    await writeTextUniversal(it.yaml_snippet || "");
                                    setSugFeedback({
                                      type: "ok",
                                      text: `YAML copiado para "${it.name}".`,
                                    });
                                  }}
                                >
                                  <Copy size={12} aria-hidden="true" />
                                  <span>YAML</span>
                                </button>
                                {suggestedIsAdmin && (
                                  <>
                                    {it.status !== "agregada" && (
                                      <button
                                        type="button"
                                        className="btn btn-wa btn-compact"
                                        disabled={busy}
                                        onClick={() => handleSugApprove(it)}
                                      >
                                        <CheckCheck size={12} aria-hidden="true" />
                                        <span>{busy ? "..." : "Agregar a SIPAC"}</span>
                                      </button>
                                    )}
                                    {it.status !== "descartada" ? (
                                      <button
                                        type="button"
                                        className="btn btn-outline btn-compact"
                                        disabled={busy}
                                        onClick={() => handleSugStatus(it, "descartada")}
                                      >
                                        <XCircle size={12} aria-hidden="true" />
                                        <span>Descartar</span>
                                      </button>
                                    ) : (
                                      <button
                                        type="button"
                                        className="btn btn-outline btn-compact"
                                        disabled={busy}
                                        onClick={() => handleSugStatus(it, "pendiente")}
                                      >
                                        <span>Reactivar</span>
                                      </button>
                                    )}
                                    <button
                                      type="button"
                                      className="btn btn-outline btn-compact"
                                      disabled={busy}
                                      onClick={() => handleSugDelete(it)}
                                      title="Eliminar del buzón"
                                    >
                                      <Trash2 size={12} aria-hidden="true" />
                                    </button>
                                  </>
                                )}
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {watchModalOpen && (
        <div className="modal-backdrop" onClick={() => setWatchModalOpen(false)}>
          <div className="modal modal--wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <div className="modal-head__brand">
                <img
                  src="/img/logo-cibernetica.png"
                  alt="SIPAC Vigilancia"
                  className="modal-head__logo"
                />
                <div>
                  <h2>Vigilancia Especial de Turno</h2>
                  <div className="ficha-sub">
                    Cualquier coincidencia nueva sube automáticamente a nivel Crítico (86+) y dispara alerta
                  </div>
                </div>
              </div>
              <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                <button
                  type="button"
                  className="btn btn-outline btn-compact"
                  onClick={() => {
                    setWatchModalOpen(false);
                    openConfigModal("alerts");
                  }}
                  title="Configurar Bot de Telegram o Webhook para alertas externas"
                >
                  <FaTelegram size={13} aria-hidden="true" />
                  <span>Telegram / Webhook</span>
                </button>
                <button
                  type="button"
                  className="btn btn-outline btn-compact"
                  onClick={() => setWatchModalOpen(false)}
                >
                  Cerrar
                </button>
              </div>
            </div>

            <div className="modal-body">
              {watchFeedback && (
                <div className={`sug-feedback sug-feedback--${watchFeedback.type}`} role="status">
                  {watchFeedback.text}
                </div>
              )}

              <form className="watch-form" onSubmit={handleWatchSubmit}>
                <input
                  type="text"
                  className="sug-input"
                  style={{ flex: "1 1 220px" }}
                  placeholder="Palabra clave, nombre, placa, financiera, colonia..."
                  value={watchInput}
                  onChange={(e) => setWatchInput(e.target.value)}
                  required
                />
                <input
                  type="text"
                  className="sug-input"
                  style={{ flex: "1 1 180px" }}
                  placeholder="Motivo / nota de turno (opcional)"
                  value={watchNotesInput}
                  onChange={(e) => setWatchNotesInput(e.target.value)}
                />
                <button
                  type="submit"
                  className="btn btn-primary"
                  disabled={watchSubmitting}
                >
                  <Crosshair size={14} aria-hidden="true" />
                  <span>{watchSubmitting ? "Agregando..." : "Vigilar objetivo"}</span>
                </button>
              </form>

              {watchLoading ? (
                <div className="sug-empty">Cargando objetivos de vigilancia...</div>
              ) : watchTerms.length === 0 ? (
                <div className="sug-empty">
                  Sin objetivos especiales configurados. Agrega una palabra clave para monitorearla en tiempo real.
                </div>
              ) : (
                <div className="watch-list">
                  {watchTerms.map((wt) => (
                    <div key={wt.id} className={`watch-row ${wt.active ? "active" : "paused"}`}>
                      <div className="watch-row__copy">
                        <div className="watch-row__title">
                          <span className={`watch-badge ${wt.active ? "" : "paused"}`}>
                            {wt.active ? "ACTIVO" : "PAUSADO"}
                          </span>
                          <strong>{wt.term}</strong>
                        </div>
                        <div className="watch-row__meta">
                          {wt.notes ? `${wt.notes} · ` : ""}
                          Alta: {wt.created_by || "Guardia"} · {formatDate(wt.created_at)}
                        </div>
                      </div>
                      <div className="watch-row__actions">
                        <button
                          type="button"
                          className="btn btn-outline btn-compact"
                          onClick={() => {
                            applyTopicQuery(wt.term);
                            setWatchModalOpen(false);
                          }}
                          title="Buscar coincidencias actuales en el tablero"
                        >
                          Filtrar
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-compact"
                          onClick={() => handleWatchToggle(wt.id)}
                          title={wt.active ? "Pausar objetivo" : "Reactivar objetivo"}
                        >
                          {wt.active ? <Pause size={12} aria-hidden="true" /> : <Play size={12} aria-hidden="true" />}
                        </button>
                        <button
                          type="button"
                          className="btn btn-outline btn-compact"
                          onClick={() => handleWatchDelete(wt.id)}
                          title="Eliminar objetivo"
                        >
                          <Trash2 size={12} aria-hidden="true" />
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <Suspense fallback={null}>
        <VideowallMode
          open={videowallOpen}
          items={visibleItems}
          stats={stats}
          onClose={() => setVideowallOpen(false)}
          onOpenExpediente={(target) => {
            setVideowallOpen(false);
            setDetailItem(target);
          }}
          itemMediaUrl={itemMediaUrl}
          proxyFallbackUrl={proxyFallbackUrl}
          cleanSourceName={cleanSourceName}
          stripEmojis={stripEmojis}
          formatRelative={formatRelative}
          priorityInfo={priorityInfo}
          inferItemMedia={inferItemMedia}
          MediaIcon={MediaIcon}
        />

        <InteractiveTour
          open={tutorialOpen}
          stepIndex={tutorialStep}
          setStepIndex={setTutorialStep}
          skipNext={tutorialSkipNext}
          setSkipNext={setTutorialSkipNext}
          onClose={closeTutorial}
          onBeforeStep={handleTourBeforeStep}
          onDemoAction={handleTourDemoAction}
        />
      </Suspense>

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
      <Suspense fallback={null}>
        <CommandPalette
          open={cmdPaletteOpen}
          onClose={() => setCmdPaletteOpen(false)}
          municipalities={municipalities}
          placeCountMap={placeCountMap}
          activeSources={allActiveSources}
          onSelectPlace={(pl) => {
            setRegion("");
            setPlace(pl);
          }}
          onSelectSource={(srcName) => setSource(srcName)}
          onSelectCategory={(cat) => selectCategory(cat)}
          onAction={(actId) => {
            if (actId === "briefing") setBriefingModalOpen(true);
            else if (actId === "pinned") setOnlyPinned((p) => !p);
            else if (actId === "scan") handleScan();
            else if (actId === "map") setAnalyticsModalOpen(true);
            else if (actId === "videowall") setVideowallOpen(true);
            else if (actId === "watch") openWatchModal();
            else if (actId === "alerts_cfg") openConfigModal("alerts");
            else if (actId === "health") openSourcesModal("health");
            else if (actId === "audit") setAuditModalOpen(true);
            else if (actId === "operator") editOperatorName();
            else if (actId === "theme") toggleTema();
          }}
        />

        <ShiftBriefingModal
          open={briefingModalOpen}
          onClose={() => setBriefingModalOpen(false)}
          apiFetch={apiFetch}
          stats={stats}
          waConfig={waConfig}
          writeTextUniversal={writeTextUniversal}
          triggerWhatsAppUrl={triggerWhatsAppUrl}
          buildWhatsAppSendUrl={buildWhatsAppSendUrl}
          stripEmojis={stripEmojis}
          cleanSourceName={cleanSourceName}
          formatDate={formatDate}
        />

        <AuditLogModal
          open={auditModalOpen}
          onClose={() => setAuditModalOpen(false)}
          apiFetch={apiFetch}
          items={items}
          operatorName={operatorName}
          onEditOperator={editOperatorName}
          onOpenItemByUid={(uid) => {
            const target = items.find((it) => it.uid === uid);
            if (target) setDetailItem(target);
          }}
          formatDate={formatDate}
        />
      </Suspense>

      {pendingNewCount > 0 && isScrolledDown && (
        <button
          type="button"
          className="floating-new-pill"
          onClick={() => {
            setPendingNewCount(0);
            window.scrollTo({ top: 0, behavior: "smooth" });
          }}
          title="Volver arriba para ver las notas recién capturadas"
        >
          <ArrowUp size={13} aria-hidden="true" />
          <span>{pendingNewCount} {pendingNewCount === 1 ? "nota nueva" : "notas nuevas"}</span>
        </button>
      )}

      <Suspense fallback={null}>
        <AnalyticsCoahuilaModal
          open={analyticsModalOpen}
          onClose={() => setAnalyticsModalOpen(false)}
          stats={stats}
          municipalities={municipalities}
          placeCountMap={placeCountMap}
          onSelectPlace={(pl) => {
            setRegion("");
            setPlace(pl);
          }}
          onSelectRegion={(reg) => {
            setPlace("");
            setRegion(reg);
          }}
          onSelectTopic={(topic) => applyTopicQuery(topic)}
        />
      </Suspense>

      <Toaster
        theme={tema === "oscuro" ? "dark" : "light"}
        position="bottom-right"
        richColors
        closeButton
      />
    </>
  );
}
