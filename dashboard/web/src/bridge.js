export const CONTACT_MODES = {
  preview: '仅本机预演',
  ready: '预演结束',
  live: '正式投递',
  off: '已停止',
};

export function formatStamp(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const pad = (n) => String(n).padStart(2, '0');
  return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function decodeBase64Json(b64) {
  if (!b64) return null;
  const bin = atob(b64);
  const bytes = Uint8Array.from(bin, (c) => c.charCodeAt(0));
  const text = new TextDecoder().decode(bytes);
  return JSON.parse(text);
}

export function postBridge(req) {
  if (window.webkit?.messageHandlers?.panel) {
    window.webkit.messageHandlers.panel.postMessage(req);
    return true;
  }
  return false;
}
