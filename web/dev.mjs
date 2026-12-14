import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const rootDir = path.resolve(__dirname, "..");
const backendDir = path.join(rootDir, "sipac");

const isWin = process.platform === "win32";
const venvPython = isWin
  ? path.join(backendDir, ".venv", "Scripts", "python.exe")
  : path.join(backendDir, ".venv", "bin", "python");

const pythonBin = fs.existsSync(venvPython) ? venvPython : isWin ? "python" : "python3";
const viteBin = path.join(__dirname, "node_modules", "vite", "bin", "vite.js");

function freeStaleProjectPorts() {
  if (!isWin) return;
  const ps = [
    "$ports = @(5173, 8000)",
    "$killed = $false",
    "foreach ($p in $ports) {",
    "  $conns = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue",
    "  foreach ($c in $conns) {",
    "    $proc = Get-CimInstance Win32_Process -Filter \"ProcessId=$($c.OwningProcess)\" -ErrorAction SilentlyContinue",
    "    $cmd = [string]$proc.CommandLine",
    "    if ($proc -and ($cmd -match 'SIPAC|Patrullaje|uvicorn\\s+api:app|vite\\.js')) {",
    "      Write-Output \"[dev] cerrando proceso previo en puerto $p (PID=$($c.OwningProcess))\"",
    "      Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue",
    "      $killed = $true",
    "    }",
    "  }",
    "}",
    "if ($killed) { Start-Sleep -Milliseconds 600 }",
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

freeStaleProjectPorts();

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

const backend = spawn(
  pythonBin,
  ["-m", "uvicorn", "api:app", "--host", "127.0.0.1", "--port", "8000", "--no-server-header"],
  { cwd: backendDir, stdio: ["ignore", "pipe", "pipe"] }
);

const frontend = spawn(
  process.execPath,
  [viteBin, "--host", "0.0.0.0", "--port", "5173", "--strictPort"],
  { cwd: __dirname, stdio: ["ignore", "pipe", "pipe"] }
);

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

prefixStream(backend.stdout, "[backend]", process.stdout);
prefixStream(backend.stderr, "[backend]", process.stderr);
prefixStream(frontend.stdout, "[frontend]", process.stdout);
prefixStream(frontend.stderr, "[frontend]", process.stderr);

let shuttingDown = false;
function shutdown(code = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  for (const child of [backend, frontend].filter(Boolean)) {
    if (!child.killed && child.pid) {
      if (isWin) {
        try {
          execFileSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], {
            stdio: "ignore",
          });
        } catch {
          // ignore
        }
      }
      try {
        child.kill();
      } catch {
        // ignore
      }
    }
  }
  process.exit(code);
}

backend.on("exit", (code) => {
  if (!shuttingDown) {
    console.error(`[backend] salió con código ${code ?? 0}`);
    shutdown(code ?? 1);
  }
});

frontend.on("exit", (code) => {
  if (!shuttingDown) {
    console.error(`[frontend] salió con código ${code ?? 0}`);
    shutdown(code ?? 1);
  }
});

process.on("SIGINT", () => shutdown(0));
process.on("SIGTERM", () => shutdown(0));
