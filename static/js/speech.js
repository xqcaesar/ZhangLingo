import { prefs } from './state.js';
import { tr } from './i18n.js';
import { esc, icon, label, warn } from './ui.js';
let playing;
export function audioButton(text, name, lang = 'en', compact = false) {
  if (!text) return '';
  const caption = name || tr('朗读', 'Listen');
  return `<button type="button" class="${compact ? 'square' : 'btn listen'}" data-say="${esc(text)}" data-audio-lang="${lang}" ${label(caption)}>${icon('Volume2')}${compact ? '' : esc(caption)}</button>`;
}
function reset() {
  if (!playing) return;
  const { button, original } = playing;
  button.innerHTML = original.html;
  button.title = original.title;
  button.setAttribute('aria-label', original.title);
  button.classList.remove('speaking');
  playing = null;
}
export function stopSpeech() {
  if (!playing) return;
  reset();
  window.speechSynthesis?.cancel();
}
export function speak(button) {
  const synth = window.speechSynthesis;
  if (!synth) {
    warn(tr('这台设备暂不支持朗读', 'Speech is unavailable on this device.'));
    return;
  }
  const stop = playing?.button === button;
  stopSpeech();
  if (stop) return;
  const english = button.dataset.audioLang === 'en';
  const language = english ? 'en-US' : 'zh-CN';
  const voices = synth
    .getVoices()
    .filter((v) => v.localService && v.lang.toLowerCase().startsWith(language.slice(0, 2)));
  const voice = voices.find((v) => v.lang === language) || voices[0];
  const chunks = (button.dataset.say.match(/.{1,200}(?:[,.!?;，。！？；\s]|$)|.{1,200}/gs) || []).filter(Boolean);
  const original = { html: button.innerHTML, title: button.title };
  const token = (playing = { button, original });
  const title = tr('停止朗读', 'Stop reading');
  button.title = title;
  button.setAttribute('aria-label', title);
  button.innerHTML = icon('Pause') + (button.classList.contains('square') ? '' : title);
  button.classList.add('speaking');
  function next() {
    if (playing !== token) return;
    if (!chunks.length) {
      reset();
      return;
    }
    const utterance = new SpeechSynthesisUtterance(chunks.shift());
    utterance.lang = language;
    if (voice) utterance.voice = voice;
    utterance.rate = prefs.rate;
    utterance.onend = next;
    utterance.onerror = () => {
      if (playing === token) {
        reset();
        warn(tr('无法朗读，请检查系统语音包', 'Check the installed system voices.'));
      }
    };
    synth.speak(utterance);
  }
  next();
}
