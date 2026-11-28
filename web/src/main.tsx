import React from "react";
import ReactDOM from "react-dom/client";
import "@fontsource/rajdhani/latin-500.css";
import "@fontsource/rajdhani/latin-600.css";
import "@fontsource/rajdhani/latin-700.css";
import "@fontsource/share-tech-mono/latin-400.css";
import "./styles.css";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(<React.StrictMode><App /></React.StrictMode>);

if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost")) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
// Ask for notification permission after the first user interaction (iOS requires a gesture + home-screen PWA).
window.addEventListener("click", function once() {
  window.removeEventListener("click", once);
  if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
});
