/**
 * Cross-platform static web build for the Capacitor iOS container.
 *
 * The native app must call the separately hosted HTTPS API. Requiring the
 * API URL here prevents a TestFlight build from silently targeting localhost.
 */
"use strict";
const { spawnSync } = require("node:child_process");
const path = require("node:path");

const rawApiUrl = (process.env.NEXA_IOS_API_BASE_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "").trim();
if (!rawApiUrl) {
  console.error("Set NEXA_IOS_API_BASE_URL to the public HTTPS URL of the NEXA API before building iOS.");
  process.exit(1);
}

let apiUrl;
try {
  apiUrl = new URL(rawApiUrl);
} catch {
  console.error("NEXA_IOS_API_BASE_URL must be an absolute HTTPS URL.");
  process.exit(1);
}
if (apiUrl.protocol !== "https:" || apiUrl.username || apiUrl.password || apiUrl.search || apiUrl.hash) {
  console.error("NEXA_IOS_API_BASE_URL must use HTTPS and must not contain credentials, query parameters, or a fragment.");
  process.exit(1);
}

const env = {
  ...process.env,
  NEXA_TARGET: "ios",
  NEXT_PUBLIC_API_BASE_URL: apiUrl.toString().replace(/\/$/, ""),
};
const nextBin = path.join(__dirname, "..", "node_modules", "next", "dist", "bin", "next");
const result = spawnSync(process.execPath, [nextBin, "build"], {
  env,
  stdio: "inherit",
  cwd: path.join(__dirname, ".."),
});
process.exit(result.status === null ? 1 : result.status);
