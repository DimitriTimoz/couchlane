/* Small helpers shared by the screens: elements, text, sounds and notices. */

export const $ = (id) => document.getElementById(id);

export function el(tag, options = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(options)) {
        if (value === undefined || value === null || value === false) continue;
        if (name === 'class') node.className = value;
        else if (name === 'text') node.textContent = value;
        else if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
        else if (name === 'style') for (const [key, v] of Object.entries(value)) node.style.setProperty(key, v);
        else node.setAttribute(name, value === true ? '' : value);
    }
    node.append(...children.filter((child) => child !== null && child !== undefined && child !== false));
    return node;
}

export function icon(name) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', window.HUB_ICONS[name] || window.HUB_ICONS.gamepad);
    svg.append(path);
    return svg;
}

/** A button that belongs to the navigation of the current screen. */
export function button(label, onclick, options = {}) {
    return el('button', { type: 'button', class: 'k-btn', ...options, onclick, text: label });
}

// --- Text -----------------------------------------------------------------------

export function bytes(value) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
    return `${value.toFixed(value < 10 && i > 2 ? 1 : 0)} ${units[i]}`;
}

export function played(seconds) {
    if (seconds < 60) return '';
    if (seconds < 3600) return `${Math.round(seconds / 60)} min played`;
    const hours = seconds / 3600;
    return `${hours < 10 ? hours.toFixed(1).replace('.0', '') : Math.round(hours)} h played`;
}

export function ago(time) {
    if (!time) return '';
    const day = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const days = Math.round((day(new Date()) - day(new Date(time * 1000))) / 86400000);
    if (days <= 0) return 'today';
    if (days === 1) return 'yesterday';
    if (days < 30) return `${days} days ago`;
    return new Date(time * 1000).toLocaleDateString([], { month: 'long', year: 'numeric' });
}

export function clock(seconds) {
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    return hours ? `${hours} h ${String(minutes).padStart(2, '0')}` : `${minutes} min`;
}

// --- Sound ------------------------------------------------------------------------

let audio;
export const sounds = { on: true };
const NOTES = {
    move: [[660, 0, 0.05, 0.03]],
    page: [[440, 0, 0.07, 0.04], [660, 0.04, 0.08, 0.03]],
    accept: [[620, 0, 0.09, 0.05], [930, 0.05, 0.16, 0.05]],
    back: [[520, 0, 0.07, 0.04], [390, 0.04, 0.1, 0.04]],
    error: [[220, 0, 0.14, 0.06], [180, 0.09, 0.18, 0.06]],
};

export function sound(name) {
    if (!sounds.on) return;
    try {
        audio ??= new AudioContext();
        if (audio.state === 'suspended') audio.resume();
        for (const [frequency, delay, seconds, volume] of NOTES[name]) {
            const oscillator = audio.createOscillator();
            const gain = audio.createGain();
            const start = audio.currentTime + delay;
            oscillator.type = 'triangle';
            oscillator.frequency.value = frequency;
            gain.gain.setValueAtTime(0.0001, start);
            gain.gain.exponentialRampToValueAtTime(volume, start + 0.008);
            gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
            oscillator.connect(gain).connect(audio.destination);
            oscillator.start(start);
            oscillator.stop(start + seconds + 0.02);
        }
    } catch { /* The menu works without sound. */ }
}

// --- Notices --------------------------------------------------------------------------

let noticeTimer;
export function notify(text, kind = 'error') {
    $('notice').textContent = text;
    $('notice').hidden = false;
    clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => { $('notice').hidden = true; }, kind === 'error' ? 8000 : 3500);
    if (kind === 'error') sound('error');
}
