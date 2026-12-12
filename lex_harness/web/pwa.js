"use strict";

const pairingError = document.getElementById("pairing-error");
if (pairingError) pairingError.hidden = new URLSearchParams(location.search).get("pairing") !== "failed";
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/service-worker.js").catch(() => {});
}
