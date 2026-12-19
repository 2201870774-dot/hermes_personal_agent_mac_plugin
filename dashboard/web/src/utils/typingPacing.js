/**
 * Human-like inter-bubble typing rhythm for DesktopChatPort & PetModeView.
 * Mirrors peliane_delivery.py typing_delay() for consistent pacing across QQ and Desktop.
 */
export function interBubbleDelayMs(text, pacingMult = 1.0) {
  const n = String(text || '').trim().length;
  const baseSec = Math.max(0.6, Math.min(3.2, 0.45 + n / 7.0));
  const jitter = 0.85 + Math.random() * 0.3;
  const sec = Math.max(0.5, Math.min(3.6, baseSec * (Number(pacingMult) || 1.0) * jitter));
  return Math.round(sec * 1000);
}

/**
 * Progressively reveal multi-bubble assistant replies with a natural "typing..." indicator.
 * Returns a cancel function to clear pending timers.
 */
export function scheduleBubbleReveal({
  messages,
  bubbles,
  pacingMult = 1.0,
  structured = false,
  onUpdate,
  onTypingChange,
}) {
  const list = Array.isArray(messages) ? messages : [];
  const count = Array.isArray(bubbles) ? bubbles.length : 0;
  if (count <= 1 || structured || list.length < count) {
    onTypingChange?.(false);
    onUpdate?.(list);
    return () => {};
  }

  const prefix = list.slice(0, list.length - count);
  const replyMsgs = list.slice(list.length - count);
  let cancelled = false;
  let timer = null;

  onUpdate?.([...prefix, replyMsgs[0]]);
  onTypingChange?.(true);

  let idx = 1;
  const step = () => {
    if (cancelled) return;
    const nextMsg = replyMsgs[idx];
    const delay = interBubbleDelayMs(nextMsg?.text, pacingMult);
    timer = window.setTimeout(() => {
      if (cancelled) return;
      idx += 1;
      onUpdate?.([...prefix, ...replyMsgs.slice(0, idx)]);
      if (idx < replyMsgs.length) {
        step();
      } else {
        onTypingChange?.(false);
      }
    }, delay);
  };
  step();

  return () => {
    cancelled = true;
    if (timer) window.clearTimeout(timer);
    onTypingChange?.(false);
  };
}
