import { prefs } from './state.js';
let audioCtx = null;
export function playSfx(kind) {
  if (!prefs.sfx) return;
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    if (!audioCtx) audioCtx = new AC();
    if (audioCtx.state === 'suspended') audioCtx.resume();
    const now = audioCtx.currentTime;
    const tone = (freq, start, dur, type = 'sine', vol = 0.08) => {
      const o = audioCtx.createOscillator(),
        g = audioCtx.createGain();
      o.type = type;
      o.frequency.setValueAtTime(freq, now + start);
      g.gain.setValueAtTime(0.001, now + start);
      g.gain.exponentialRampToValueAtTime(vol, now + start + 0.014);
      g.gain.exponentialRampToValueAtTime(0.001, now + start + dur);
      o.connect(g);
      g.connect(audioCtx.destination);
      o.start(now + start);
      o.stop(now + start + dur + 0.02);
    };
    if (kind === 'pop') tone(520, 0, 0.055, 'triangle', 0.055);
    else if (kind === 'flip') {
      tone(420, 0, 0.065, 'sine', 0.055);
      tone(640, 0.04, 0.075, 'sine', 0.05);
    } else if (kind === 'ding') {
      tone(587.3, 0, 0.11, 'triangle', 0.09);
      tone(880.0, 0.085, 0.19, 'triangle', 0.1);
    } else if (kind === 'chirp') {
      tone(740, 0, 0.065, 'sine', 0.07);
      tone(988, 0.055, 0.09, 'sine', 0.07);
    }
  } catch {
    /* Audio is optional when autoplay or the device is unavailable. */
  }
}
