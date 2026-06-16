const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("codely", {
  pickDirectory: () => ipcRenderer.invoke("pick-directory"),
  backendPort: () => ipcRenderer.invoke("backend-port"),
});
