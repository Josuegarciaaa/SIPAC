import { execFile, execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const backendDir = path.join(rootDir, "sipac");
const rsshubDir = path.join(rootDir, "rsshub");
const rsshubComposeFile = path.join(rsshubDir, "docker-compose.yml");
const dockerDesktopExe = "C:\\Program Files\\Docker\\Docker\\Docker Desktop.exe";
const lockPath = path.join(__dirname, ".dev-server.lock");

const isWin = process.platform === "win32";
const venvPython = isWin
  ? path.join(backendDir, ".venv", "Scripts", "python.exe")
  : path.join(backendDir, ".venv", "bin", "python");

const pythonBin = fs.existsSync(venvPython) ? venvPython : isWin ? "python" : "python3";
const viteBin = path.join(__dirname, "node_modules", "vite", "bin", "vite.js");

const CRASH_WINDOW_MS = 30_000;
const MAX_CRASHES_IN_WINDOW = 4;
const RESTART_DELAY_MS = 1_200;

let backend = null;
let frontend = null;
let shuttingDown = false;
const restartTimers = { backend: null, frontend: null };
const crashHistory = { backend: [], frontend: [] };

function readLock() {
  try {
    const raw = fs.readFileSync(lockPath, "utf8");
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed.pid === "number") {
      return parsed;
    }
  } catch {
    // missing or invalid lockfile
  }
  return null;
}

function writeLock() {
  const payload = JSON.stringify({ pid: process.pid, startedAt: Date.now() });
  fs.writeFileSync(lockPath, payload, "utf8");
}

function ownsLock() {
  if (!fs.existsSync(lockPath)) return true;
  const lock = readLock();
  return lock?.pid === process.pid;
}

function releaseLock() {
  const lock = readLock();
  if (lock?.pid === process.pid) {
    try {
      fs.unlinkSync(lockPath);
    } catch {
      // ignore cleanup errors
    }
  }
}

function prefixStream(stream, tag, out) {
  let buf = "";
  stream.on("data", (chunk) => {
    buf += chunk.toString();
    const lines = buf.split(/\r?\n/);
    buf = lines.pop() ?? "";
    for (const line of lines) {
      out.write(`${tag} ${line}\n`);
    }
  });
  stream.on("end", () => {
    if (buf) out.write(`${tag} ${buf}\n`);
  });
}

function isPortListening(port, timeoutMs = 250) {
  return new Promise((resolve) => {
    const socket = new net.Socket();
    let settled = false;
    const finish = (val) => {
      if (settled) return;
      settled = true;
      try {
        socket.destroy();
      } catch {
        // ignore
      }
      resolve(val);
    };
    socket.setTimeout(timeoutMs);
    socket.once("connect", () => finish(true));
    socket.once("timeout", () => finish(false));
    socket.once("error", () => finish(false));
    socket.connect(port, "127.0.0.1");
  });
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function waitForPortsFree(ports, maxWaitMs = 5_000) {
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline && !shuttingDown) {
    const statuses = await Promise.all(ports.map((p) => isPortListening(p, 200)));
    if (statuses.every((busy) => !busy)) return true;
    await sleep(150);
  }
  return false;
}

async function waitForPortReady(port, maxWaitMs = 12_000) {
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline && !shuttingDown) {
    if (await isPortListening(port, 250)) return true;
    await sleep(150);
  }
  return false;
}

function readEnvValue(filePath, key) {
  try {
    if (!fs.existsSync(filePath)) return "";
    const content = fs.readFileSync(filePath, "utf8");
    for (const rawLine of content.split(/\r?\n/)) {
      const line = rawLine.trim();
      if (!line || line.startsWith("#")) continue;
      const idx = line.indexOf("=");
      if (idx === -1) continue;
      if (line.slice(0, idx).trim() === key) {
        return line.slice(idx + 1).trim().replace(/^["']|["']$/g, "");
      }
    }
  } catch {
    // ignore read errors
  }
  return "";
}

function resolveRsshubPort() {
  const envPort = Number.parseInt(process.env.RSSHUB_HOST_PORT || "", 10);
  if (Number.isInteger(envPort) && envPort > 0 && envPort < 65536) return envPort;

  const rssEnvPort = Number.parseInt(
    readEnvValue(path.join(rsshubDir, ".env"), "RSSHUB_HOST_PORT"),
    10
  );
  if (Number.isInteger(rssEnvPort) && rssEnvPort > 0 && rssEnvPort < 65536) return rssEnvPort;

  const sipacBaseUrl = readEnvValue(path.join(backendDir, ".env"), "RSSHUB_BASE_URL");
  if (sipacBaseUrl) {
    try {
      const parsed = new URL(sipacBaseUrl);
      const urlPort = Number.parseInt(parsed.port || "", 10);
      if (Number.isInteger(urlPort) && urlPort > 0 && urlPort < 65536) return urlPort;
    } catch {
      // ignore invalid url
    }
  }
  return 18120;
}

function checkRsshubHealth(port, timeoutMs = 1_500) {
  return new Promise((resolve) => {
    let settled = false;
    const done = (ok) => {
      if (settled) return;
      settled = true;
      resolve(ok);
    };
    const req = http.get(
      {
        hostname: "127.0.0.1",
        port,
        path: "/healthz",
        timeout: timeoutMs,
      },
      (res) => {
        res.resume();
        done(res.statusCode === 200);
      }
    );
    req.on("timeout", () => {
      req.destroy();
      done(false);
    });
    req.on("error", () => done(false));
  });
}

async function waitForRsshubHealth(port, maxWaitMs = 20_000) {
  const deadline = Date.now() + maxWaitMs;
  while (Date.now() < deadline && !shuttingDown && ownsLock()) {
    if (await checkRsshubHealth(port, 1_500)) return true;
    await sleep(1_000);
  }
  return false;
}

function isDockerDaemonReady(timeoutMs = 5_000) {
  return new Promise((resolve) => {
    execFile(
      "docker",
      ["info", "--format", "{{.ServerVersion}}"],
      { timeout: timeoutMs, windowsHide: true },
      (err, stdout) => {
        if (err) return resolve(false);
        resolve(Boolean(String(stdout || "").trim()));
      }
    );
  });
}

function runDockerComposeUp() {
  return new Promise((resolve) => {
    let settled = false;
    const done = (code) => {
      if (settled) return;
      settled = true;
      resolve(code);
    };
    let proc;
    try {
      proc = spawn("docker", ["compose", "-f", rsshubComposeFile, "up", "-d"], {
        cwd: rsshubDir,
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      });
    } catch (err) {
      console.error(`[rsshub] No se pudo ejecutar docker compose: ${err?.message || err}`);
      return done(-1);
    }
    prefixStream(proc.stdout, "[rsshub]", process.stdout);
    prefixStream(proc.stderr, "[rsshub]", process.stderr);
    proc.on("error", (err) => {
      console.error(`[rsshub] Error al invocar Docker: ${err?.message || err}`);
      done(-1);
    });
    proc.on("exit", (code) => done(code ?? -1));
  });
}

async function startRsshubAfterDockerDesktop(rsshubPort) {
  const deadline = Date.now() + 75_000;
  let dockerReady = false;
  while (Date.now() < deadline && !shuttingDown && ownsLock()) {
    if (await isDockerDaemonReady(4_000)) {
      dockerReady = true;
      break;
    }
    await sleep(2_500);
  }
  if (shuttingDown || !ownsLock()) return;
  if (!dockerReady) {
    console.error(
      "[rsshub] Docker Desktop tardó más de 75s en responder; SIPAC seguirá con fuentes web y respaldo Google News."
    );
    return;
  }
  console.log("[rsshub] Docker Engine listo; iniciando contenedores (rsshub, browserless, redis)...");
  const code = await runDockerComposeUp();
  if (shuttingDown || !ownsLock()) return;
  if (code !== 0) {
    console.error(`[rsshub] docker compose finalizó con código ${code}.`);
    return;
  }
  const healthy = await waitForRsshubHealth(rsshubPort, 25_000);
  if (shuttingDown || !ownsLock()) return;
  if (healthy) {
    console.log(`[rsshub] RSSHub listo en http://127.0.0.1:${rsshubPort}`);
  } else {
    console.error(
      `[rsshub] Contenedores arriba, pero http://127.0.0.1:${rsshubPort}/healthz aún está calentando.`
    );
  }
}

async function ensureRsshubRunning() {
  if (process.env.SIPAC_SKIP_RSSHUB === "1") {
    console.log("[rsshub] Omitido por SIPAC_SKIP_RSSHUB=1.");
    return { mode: "skipped" };
  }
  if (!fs.existsSync(rsshubComposeFile)) {
    console.log("[rsshub] No se encontró rsshub/docker-compose.yml; omitiendo.");
    return { mode: "missing" };
  }

  const rsshubPort = resolveRsshubPort();
  if (await checkRsshubHealth(rsshubPort, 1_500)) {
    console.log(`[rsshub] RSSHub Docker ya activo en http://127.0.0.1:${rsshubPort}`);
    return { mode: "ready" };
  }

  if (await isDockerDaemonReady(5_000)) {
    console.log("[rsshub] Iniciando contenedores Docker (rsshub, browserless, redis)...");
    const code = await runDockerComposeUp();
    if (code === 0) {
      const healthy = await waitForRsshubHealth(rsshubPort, 20_000);
      if (healthy) {
        console.log(`[rsshub] RSSHub listo en http://127.0.0.1:${rsshubPort}`);
      } else {
        console.error(
          `[rsshub] Advertencia: http://127.0.0.1:${rsshubPort}/healthz aún no responde; SIPAC arrancará de todas formas.`
        );
      }
    } else {
      console.error(
        `[rsshub] Advertencia: docker compose terminó con código ${code}; SIPAC continuará con fuentes web y respaldo Google News.`
      );
    }
    return { mode: "sync_done" };
  }

  if (isWin && fs.existsSync(dockerDesktopExe)) {
    try {
      const ddProc = spawn(dockerDesktopExe, [], {
        detached: true,
        stdio: "ignore",
        windowsHide: true,
      });
      ddProc.unref();
      console.log(
        "[rsshub] Docker Desktop apagado; iniciándolo en segundo plano (SIPAC arrancará mientras tanto)..."
      );
      void startRsshubAfterDockerDesktop(rsshubPort);
      return { mode: "background_desktop" };
    } catch (err) {
      console.error(`[rsshub] No se pudo iniciar Docker Desktop: ${err?.message || err}`);
    }
  }

  console.log(
    "[rsshub] Docker no disponible; SIPAC operará con fuentes web y respaldo Google News."
  );
  return { mode: "unavailable" };
}

function killProcessTree(pid) {
  if (!pid) return;
  if (isWin) {
    try {
      execFileSync("taskkill", ["/PID", String(pid), "/T", "/F"], {
        stdio: "ignore",
      });
    } catch {
      // ignore if already exited
    }
  }
}

async function takeoverAndFreePorts() {
  const prevLock = readLock();
  // Write lock FIRST so any previous dev.mjs detects loss of ownership and exits cleanly with 0
  writeLock();

  if (isWin) {
    const prevPid = Number.isInteger(prevLock?.pid) ? prevLock.pid : -1;
    const ps = [
      `$selfPid = ${process.pid}`,
      `$prevPid = ${prevPid}`,
      "$killed = New-Object 'System.Collections.Generic.HashSet[int]'",
      "function Kill-Tree([int]$targetPid, [string]$reason) {",
      "  if ($targetPid -le 0 -or $targetPid -eq $selfPid -or $killed.Contains($targetPid)) { return }",
      "  [void]$killed.Add($targetPid)",
      "  Write-Output \"[dev] relevo limpio: cerrando $reason (PID=$targetPid)\"",
      "  & taskkill.exe /PID $targetPid /T /F *> $null",
      "}",
      "$procs = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue",
      "foreach ($proc in $procs) {",
      "  $pIdVal = [int]$proc.ProcessId",
      "  if ($pIdVal -eq $selfPid) { continue }",
      "  $name = [string]$proc.Name",
      "  $cmd = [string]$proc.CommandLine",
      "  if (($pIdVal -eq $prevPid -and $prevPid -gt 0) -or ($name -match '^node' -and $cmd -match 'dev\\.mjs' -and $cmd -match 'Patrullaje|web')) {",
      "    Kill-Tree $pIdVal 'supervisor previo'",
      "  }",
      "}",
      "$ports = @(5173, 8000)",
      "foreach ($p in $ports) {",
      "  $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue",
      "  foreach ($c in $conns) {",
      "    $owner = [int]$c.OwningProcess",
      "    if ($owner -eq $selfPid -or $killed.Contains($owner)) { continue }",
      "    $proc = Get-CimInstance Win32_Process -Filter \"ProcessId=$owner\" -ErrorAction SilentlyContinue",
      "    $cmd = [string]$proc.CommandLine",
      "    if ($proc -and ($cmd -match 'SIPAC|Patrullaje|uvicorn\\s+api:app|vite\\.js')) {",
      "      Kill-Tree $owner \"proceso previo en puerto $p\"",
      "    }",
      "  }",
      "}",
    ].join("; ");
    try {
      const out = execFileSync("powershell.exe", ["-NoProfile", "-Command", ps], {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      });
      if (out && out.trim()) {
        process.stdout.write(out);
      }
    } catch {
      // ignore cleanup failures
    }
  }

  const freed = await waitForPortsFree([5173, 8000], 5_000);
  if (!freed) {
    console.error("[dev] Advertencia: uno de los puertos 5173/8000 sigue ocupado tras esperar 5s.");
  }
}

function handleChildExit(key, label, code, restartFn) {
  if (shuttingDown) return;
  if (!ownsLock()) {
    console.log("[dev] Otra instancia de SIPAC tomó los puertos 5173/8000; cerrando esta sesión limpiamente.");
    shutdown(0);
    return;
  }

  const now = Date.now();
  crashHistory[key] = crashHistory[key].filter((ts) => now - ts < CRASH_WINDOW_MS);
  crashHistory[key].push(now);

  if (crashHistory[key].length >= MAX_CRASHES_IN_WINDOW) {
    console.error(`[dev] ${label} falló repetidamente (código ${code ?? 0}); deteniendo supervisor.`);
    shutdown(1);
    return;
  }

  console.error(
    `[dev] ${label} salió inesperadamente (código ${code ?? 0}); reiniciando automáticamente en 1.2s...`
  );
  if (restartTimers[key]) {
    clearTimeout(restartTimers[key]);
  }
  restartTimers[key] = setTimeout(() => {
    restartTimers[key] = null;
    if (!shuttingDown && ownsLock()) {
      restartFn();
    }
  }, RESTART_DELAY_MS);
}

function startBackend() {
  const proc = spawn(
    pythonBin,
    ["-m", "uvicorn", "api:app", "--host", "127.0.0.1", "--port", "8000", "--no-server-header"],
    { cwd: backendDir, stdio: ["ignore", "pipe", "pipe"] }
  );
  backend = proc;
  prefixStream(proc.stdout, "[backend]", process.stdout);
  prefixStream(proc.stderr, "[backend]", process.stderr);
  proc.on("exit", (code) => {
    if (backend !== proc) return;
    handleChildExit("backend", "[backend]", code, startBackend);
  });
}

function startFrontend() {
  const proc = spawn(
    process.execPath,
    [viteBin, "--host", "0.0.0.0", "--port", "5173", "--strictPort"],
    { cwd: __dirname, stdio: ["ignore", "pipe", "pipe"] }
  );
  frontend = proc;
  prefixStream(proc.stdout, "[frontend]", process.stdout);
  prefixStream(proc.stderr, "[frontend]", process.stderr);
  proc.on("exit", (code) => {
    if (frontend !== proc) return;
    handleChildExit("frontend", "[frontend]", code, startFrontend);
  });
}

function printLanUrls() {
  const ifaces = os.networkInterfaces();
  const allLanIps = Object.values(ifaces)
    .flat()
    .filter((n) => n && n.family === "IPv4" && !n.internal && !n.address.startsWith("169.254."))
    .map((n) => n.address);
  const realLanIps = allLanIps.filter((ip) => !ip.endsWith(".1"));
  const showIps = realLanIps.length > 0 ? realLanIps : allLanIps;
  if (showIps.length > 0) {
    console.log(`[dev] Acceso en Red Local: ${showIps.map((ip) => `http://${ip}:5173`).join(" | ")}`);
  }
}

function shutdown(code = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  if (restartTimers.backend) clearTimeout(restartTimers.backend);
  if (restartTimers.frontend) clearTimeout(restartTimers.frontend);
  releaseLock();
  if (process.env.SIPAC_STOP_RSSHUB_ON_EXIT === "1" && fs.existsSync(rsshubComposeFile)) {
    try {
      console.log("[rsshub] Deteniendo contenedores Docker...");
      execFileSync("docker", ["compose", "-f", rsshubComposeFile, "down"], {
        cwd: rsshubDir,
        stdio: "ignore",
        windowsHide: true,
      });
    } catch {
      // ignore docker stop errors on exit
    }
  }
  for (const child of [backend, frontend].filter(Boolean)) {
    if (!child.killed && child.pid) {
      killProcessTree(child.pid);
      try {
        child.kill();
      } catch {
        // ignore
      }
    }
  }
  process.exit(code);
}

process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));
process.on("SIGHUP", () => shutdown(0));

async function main() {
  await takeoverAndFreePorts();
  if (shuttingDown || !ownsLock()) return;
  printLanUrls();
  await ensureRsshubRunning();
  if (shuttingDown || !ownsLock()) return;
  startBackend();
  const backendReady = await waitForPortReady(8000, 12_000);
  if (shuttingDown || !ownsLock()) return;
  if (!backendReady) {
    console.error("[dev] Advertencia: backend (:8000) tardó más de 12s en abrir; iniciando frontend.");
  }
  startFrontend();
}

main().catch((err) => {
  console.error("[dev] Error fatal en supervisor:", err);
  shutdown(1);
});
