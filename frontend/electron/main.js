// Electron main process (CommonJS — no build step needed).
const { app, BrowserWindow, ipcMain, dialog } = require("electron");
const path = require("path");
const { spawn } = require("child_process");

let backendProc = null;
const BACKEND_PORT = process.env.CODELY_PORT || "8765";
const isDev = process.env.CODELY_DEV === "1";

// In dev the backend is started by the `dev:backend` npm script. When packaged,
// spawn it ourselves via uv. (Swap this for a bundled binary when you ship.)
function startBackendIfPackaged() {
  if (isDev) return;
  const backendDir = path.join(__dirname, "..", "..", "backend");
  const home = process.env.HOME || "";
  try {
    backendProc = spawn("uv", ["run", "--directory", backendDir, "codely-backend"], {
      env: {
        ...process.env,
        CODELY_PORT: BACKEND_PORT,
        PATH: [`${home}/.local/bin`, `${home}/.cargo/bin`, "/usr/local/bin", "/opt/homebrew/bin", process.env.PATH || ""].join(":"),
      },
      stdio: "inherit",
    });
  } catch (e) {
    console.error("Failed to start backend:", e);
  }
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1180,
    height: 800,
    minWidth: 720,
    backgroundColor: "#0c0d10",
    title: "Codely",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  if (isDev) {
    win.loadURL("http://127.0.0.1:5173");
    win.webContents.openDevTools({ mode: "detach" });
  } else {
    win.loadFile(path.join(__dirname, "..", "dist", "index.html"));
  }
}

ipcMain.handle("pick-directory", async () => {
  const r = await dialog.showOpenDialog({ properties: ["openDirectory"] });
  return r.canceled ? null : r.filePaths[0];
});
ipcMain.handle("backend-port", () => BACKEND_PORT);

app.whenReady().then(() => {
  startBackendIfPackaged();
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

function shutdown() {
  if (backendProc) {
    backendProc.kill();
    backendProc = null;
  }
}
app.on("before-quit", shutdown);
app.on("window-all-closed", () => {
  shutdown();
  if (process.platform !== "darwin") app.quit();
});
