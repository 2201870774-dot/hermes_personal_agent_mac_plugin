/**
 * Web Audio API Dual-Band Real-Time Lip-Sync Player
 * Algorithm inspired by momori777/Artemis (live2d/index.html, Apache 2.0):
 * Computes per-frame RMS volume (mouth openness -> VRM `aa`) and high-frequency
 * formant/sibilant energy >2kHz (mouth shape -> VRM `ih`/`ou`/`ee`) with instant stop/interrupt.
 */

function base64ToArrayBuffer(b64) {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes.buffer;
}

class LipSyncPlayer {
  constructor() {
    this.ctx = null;
    this.analyser = null;
    this.freqData = null;
    this.source = null;
    this.active = false;
    this.volume = 0;
    this.freq = 0;
    this._onEnded = null;
  }

  _ensureContext() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return false;
      this.ctx = new AC();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 256;
      this.analyser.smoothingTimeConstant = 0.55;
      this.freqData = new Uint8Array(this.analyser.frequencyBinCount);
    }
    if (this.ctx.state === 'suspended') {
      this.ctx.resume().catch(() => {});
    }
    return true;
  }

  async playBase64Wav(b64, onEnded) {
    this.stop();
    if (!b64 || !this._ensureContext()) {
      onEnded?.();
      return false;
    }
    try {
      const buf = await this.ctx.decodeAudioData(base64ToArrayBuffer(b64));
      const src = this.ctx.createBufferSource();
      src.buffer = buf;
      src.connect(this.analyser);
      this.analyser.connect(this.ctx.destination);
      this.source = src;
      this.active = true;
      this._onEnded = onEnded || null;
      src.onended = () => {
        if (this.source === src) {
          this.source = null;
          this.active = false;
          this.volume = 0;
          this.freq = 0;
          const cb = this._onEnded;
          this._onEnded = null;
          cb?.();
        }
      };
      src.start(0);
      return true;
    } catch {
      this.active = false;
      onEnded?.();
      return false;
    }
  }

  stop() {
    this._onEnded = null;
    if (this.source) {
      try {
        this.source.onended = null;
        this.source.stop();
        this.source.disconnect();
      } catch {}
      this.source = null;
    }
    this.active = false;
    this.volume = 0;
    this.freq = 0;
  }

  /** Sample current frame's dual-band lip-sync metrics (0..1). */
  sample() {
    if (!this.active || !this.analyser || !this.freqData) {
      this.volume *= 0.7;
      this.freq *= 0.7;
      return { active: false, volume: this.volume, freq: this.freq };
    }
    this.analyser.getByteFrequencyData(this.freqData);
    const len = this.freqData.length;
    let sumSq = 0;
    for (let i = 0; i < len; i++) {
      const n = this.freqData[i] / 255;
      sumSq += n * n;
    }
    const rms = Math.sqrt(sumSq / len);

    // High-frequency formant/sibilant band (top 60% of bins ~ >2kHz)
    const highStart = Math.floor(len * 0.4);
    let highSum = 0;
    for (let i = highStart; i < len; i++) {
      highSum += this.freqData[i] / 255;
    }
    const highFreq = highSum / Math.max(1, len - highStart);

    this.volume = this.volume + (rms - this.volume) * 0.28;
    this.freq = this.freq + (highFreq - this.freq) * 0.22;
    return { active: true, volume: this.volume, freq: this.freq };
  }
}

export const lipSyncPlayer = new LipSyncPlayer();
