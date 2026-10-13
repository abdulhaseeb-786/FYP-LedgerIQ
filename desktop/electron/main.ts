import { spawn, type ChildProcess } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { app, BrowserWindow, dialog, shell } from "electron";

const here = fileURLToPath(new URL(".", import.meta.url));
const DEV_SERVER = process.env.VITE_DEV_SERVER_URL;

const BACKEND_PORT = Number(process.env.LEDGERIQ_PORT ?? 8000);
const BACKEND_ORIGIN = `http://127.0.0.1:${BACKEND_PORT}`;

// How long to wait for the backend to answer before telling the user something
// is wrong. Generous: the first launch after an update runs schema migrations.
const START_TIMEOUT_MS = 60_000;

let backend: ChildProcess | null = null;
let shuttingDown = false;

/**
 * The backend runs as a child of the desktop process rather than as a service.
 *
 * That is the privacy claim made concrete: close the window and nothing is
 * left listening, and there is no moment at which client data exists outside a
 * process the user started. It also means an uninstall genuinely removes the
 * application rather than leaving a service behind.
 */
function backendCommand(): { command: string; args: string[]; cwd: string } {
  if (app.isPackaged) {
    // The frozen backend, shipped alongside the app.
    const root = join(process.resourcesPath, "backend");
    const executable = join(root, process.platform === "win32" ? "ledgeriq-backend.exe" : "ledgeriq-backend");
    return { command: executable, args: ["serve", "--port", String(BACKEND_PORT)], cwd: root };
  }

  // In development, run from the source tree with whichever interpreter the
  // developer has configured.
  const root = join(here, "..", "..", "backend");
  return {
    command: process.env.LEDGERIQ_PYTHON ?? "python",
    args: ["-m", "ledgeriq", "serve", "--port", String(BACKEND_PORT)],
    cwd: root,
  };
}

function startBackend(): void {
  if (DEV_SERVER && process.env.LEDGERIQ_MANAGED_BACKEND !== "1") {
    // The developer runs the backend themselves so they can watch its logs.
    return;
  }

  const { command, args, cwd } = backendCommand();
  if (app.isPackaged && !existsSync(command)) {
    dialog.showErrorBox(
      "LedgerIQ",
      `The application files are incomplete: ${command} is missing.\n\n` +
        "Reinstall LedgerIQ.",
    );
    app.quit();
    return;
  }

  backend = spawn(command, args, { cwd, stdio: app.isPackaged ? "ignore" : "inherit" });

  backend.on("error", (error) => {
    dialog.showErrorBox("LedgerIQ", `The backend could not be started.\n\n${error.message}`);
    app.quit();
  });

  backend.on("exit", (code) => {
    if (shuttingDown) return;
    dialog.showErrorBox(
      "LedgerIQ",
      `The backend stopped unexpectedly (exit code ${code}).\n\n` +
        "Your work is saved. Start LedgerIQ again; if it keeps happening, " +
        "run 'ledgeriq doctor' or send your supplier a support bundle.",
    );
    app.quit();
  });
}

/** Poll until the backend answers, rather than guessing at a delay. */
async function waitForBackend(): Promise<boolean> {
  const deadline = Date.now() + START_TIMEOUT_MS;

  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${BACKEND_ORIGIN}/health`);
      if (response.ok) return true;
    } catch {
      // Not up yet.
    }
    await new Promise((resolve) => setTimeout(resolve, 250));
  }
  return false;
}

function createWindow(): void {
  const window = new BrowserWindow({
    width: 1680,
    height: 1000,
    minWidth: 1200,
    minHeight: 700,
    backgroundColor: "#f2f3f5",
    title: "LedgerIQ",
    show: false,
    webPreferences: {
      // Nothing in the interface needs Node. Keeping the renderer sandboxed
      // means a malformed client document cannot reach the file system.
      nodeIntegration: false,
      contextIsolation: true,
      sandbox: true,
      // The interface only ever talks to loopback; there is no remote content.
      webSecurity: true,
    },
  });

  window.once("ready-to-show", () => window.show());

  // Client documents can contain links. They open in the user's browser, never
  // inside the application frame.
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) void shell.openExternal(url);
    return { action: "deny" };
  });

  // Nothing may navigate this window away from the application itself.
  window.webContents.on("will-navigate", (event, url) => {
    const allowed = DEV_SERVER ? url.startsWith(DEV_SERVER) : url.startsWith("file://");
    if (!allowed) {
      event.preventDefault();
      if (/^https?:/i.test(url)) void shell.openExternal(url);
    }
  });

  if (DEV_SERVER) {
    void window.loadURL(DEV_SERVER);
    window.webContents.openDevTools({ mode: "detach" });
  } else {
    void window.loadFile(join(here, "..", "dist", "index.html"));
  }
}

// A second instance would race the first for the database and the port.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const [window] = BrowserWindow.getAllWindows();
    if (window) {
      if (window.isMinimized()) window.restore();
      window.focus();
    }
  });

  app.whenReady().then(async () => {
    startBackend();

    if (!DEV_SERVER || process.env.LEDGERIQ_MANAGED_BACKEND === "1") {
      if (!(await waitForBackend())) {
        dialog.showErrorBox(
          "LedgerIQ",
          "The backend did not start within a minute.\n\n" +
            "Another copy may already be running, or port " +
            `${BACKEND_PORT} may be in use by something else.`,
        );
        app.quit();
        return;
      }
    }

    createWindow();

    app.on("activate", () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow();
    });
  });
}

function stopBackend(): void {
  shuttingDown = true;
  backend?.kill();
  backend = null;
}

app.on("window-all-closed", () => {
  stopBackend();
  app.quit();
});

app.on("before-quit", stopBackend);
// A crash or a SIGTERM must not orphan the backend holding the database.
process.on("exit", stopBackend);
