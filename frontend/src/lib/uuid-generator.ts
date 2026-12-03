// Generate a UUID that works in both server and browser environments
export function generateUUID(): string {
  // Check if we're in Node.js environment with crypto module
  if (typeof global !== "undefined" && global.crypto?.randomUUID) {
    return global.crypto.randomUUID();
  }

  // Fallback for browser or server without crypto support
  // Generate a v4 UUID using Math.random()
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}
