import path from "node:path";
import os from "node:os";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const HOSTNAME_LOWER = os.hostname().toLowerCase();

function isAllowedHostHeader(hostHeader) {
  if (!hostHeader) return true;
  let host = String(hostHeader).trim().toLowerCase();
  if (host.startsWith("[")) {
    const end = host.indexOf("]");
    if (end === -1) return false;
    host = host.slice(1, end);
  } else if (host.includes(":")) {
    host = host.slice(0, host.lastIndexOf(":"));
  }
  if (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "::1" ||
    host === HOSTNAME_LOWER ||
    host.endsWith(".local")
  ) {
    return true;
  }
  if (/^(10\.\d{1,3}|192\.168|172\.(?:1[6-9]|2\d|3[0-1])|26\.\d{1,3})\.\d{1,3}\.\d{1,3}$/.test(host)) {
    return true;
  }
  return false;
}

function sipacSecurityGuard() {
  return {
    name: "sipac-security-guard",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (!isAllowedHostHeader(req.headers.host)) {
          res.statusCode = 403;
          res.setHeader("Content-Type", "text/plain; charset=utf-8");
          res.end("Host no autorizado");
          return;
        }
        const rawUrl = String(req.url || "/");
        const pathname = rawUrl.split("?")[0];
        let decodedPath = pathname;
        try {
          decodedPath = decodeURIComponent(pathname);
        } catch {
          res.statusCode = 400;
          res.end("Ruta inválida");
          return;
        }
        if (
          /(?:\.\.|%2e%2e|\.env|\.git|\/sipac\/|\.db(?:$|\?)|\.sqlite|\.ya?ml$|\.py$)/i.test(
            decodedPath
          ) ||
          (decodedPath.startsWith("/@fs/") && !decodedPath.toLowerCase().includes("/web/"))
        ) {
          res.statusCode = 403;
          res.setHeader("Content-Type", "text/plain; charset=utf-8");
          res.end("Ruta bloqueada por política de seguridad");
          return;
        }
        next();
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), sipacSecurityGuard()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("coahuilaMapData")) return "data-coahuila-map";
          if (id.includes("node_modules/recharts") || id.includes("node_modules/d3-")) {
            return "vendor-recharts";
          }
          if (id.includes("node_modules/lucide-react") || id.includes("node_modules/react-icons")) {
            return "vendor-icons";
          }
          if (id.includes("node_modules/react-dom") || id.includes("node_modules/react/")) {
            return "vendor-react";
          }
        },
      },
    },
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    strictPort: true,
    cors: false,
    allowedHosts: true,
    fs: {
      strict: true,
      allow: [__dirname],
      deny: [".env", ".env.*", "*.db", "*.sqlite", "*.yaml", "*.yml", "*.py", "*.log", ".git"],
    },
    headers: {
      "X-Content-Type-Options": "nosniff",
      "X-Frame-Options": "DENY",
      "Referrer-Policy": "no-referrer",
      "Permissions-Policy": "geolocation=(), microphone=(), camera=(), payment=()",
      "Cross-Origin-Opener-Policy": "same-origin",
      "X-Permitted-Cross-Domain-Policies": "none",
    },
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        timeout: 0,
        proxyTimeout: 0,
        configure: (proxy) => {
          proxy.on("proxyReq", (proxyReq, req) => {
            if (!proxyReq || proxyReq.headersSent || proxyReq.destroyed) return;
            try {
              const rawRemote = req.socket?.remoteAddress || "127.0.0.1";
              const cleanIp = rawRemote.startsWith("::ffff:") ? rawRemote.slice(7) : rawRemote;
              proxyReq.setHeader("x-forwarded-for", cleanIp);
            } catch {
              // ignore late header write errors
            }
          });
          proxy.on("proxyRes", (proxyRes, req, res) => {
            if (req.url && req.url.startsWith("/api/stream") && res && !res.headersSent && !res.writableEnded) {
              try {
                res.setHeader("X-Accel-Buffering", "no");
                res.setHeader("Cache-Control", "no-cache, no-transform");
                proxyRes.headers["cache-control"] = "no-cache, no-transform";
              } catch {
                // ignore header write errors on aborted streams
              }
            }
          });
          proxy.on("error", (_err, _req, res) => {
            if (res && typeof res.writeHead === "function" && !res.headersSent && !res.writableEnded) {
              try {
                res.writeHead(503, {
                  "Content-Type": "application/json; charset=utf-8",
                  "Cache-Control": "no-store",
                });
                res.end(JSON.stringify({ detail: "Motor SIPAC iniciando o reconectando..." }));
              } catch {
                // ignore socket write errors
              }
            } else if (res && typeof res.end === "function" && !res.writableEnded) {
              try {
                res.end();
              } catch {
                // ignore socket end errors
              }
            }
          });
        },
      },
    },
  },
});
