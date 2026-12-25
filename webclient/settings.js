/* How this device shows the stream. Kept in this browser. */

import { guest, handed, playerOnly } from './server.js';

const MAX_PIXELS = 2560 * 1600;

/** Bitrate 0 follows the connection. */
export const settings = {
    resolution: 'auto', rate: 60, bitrate: 0, codec: 'h264', transport: 'quic',
    nintendo: false, volume: 1, muted: false, stats: false, touch: 'auto', microphone: false,
    shortcuts: { menu: { keys: 'F10', label: 'F10' } },
};
try {
    Object.assign(settings, JSON.parse(localStorage.getItem('kyber-settings')));
} catch { /* The defaults are used. */ }
if (!settings.shortcuts?.menu?.keys) settings.shortcuts = { menu: { keys: 'F10', label: 'F10' } };
if (playerOnly) {
    for (const [name, value] of handed) {
        if (['rate', 'bitrate'].includes(name) && Number(value) >= 0) settings[name] = Number(value);
        else if (['resolution', 'codec', 'transport'].includes(name)) settings[name] = value;
        else if (['stats', 'nintendo'].includes(name)) settings[name] = value === '1';
    }
}

export function save() {
    if (playerOnly) return;
    try {
        localStorage.setItem('kyber-settings', JSON.stringify(settings));
    } catch { /* A private window may refuse. */ }
}

const even = (value) => 2 * Math.round(value / 2);

/** Every pixel of this screen, as a game sees it: wider than high. */
export function screenSize() {
    const ratio = window.devicePixelRatio || 1;
    const sides = [window.screen.width * ratio, window.screen.height * ratio];
    // Phones report the size of the way they are held.
    if (matchMedia('(pointer: coarse)').matches) sides.sort((a, b) => b - a);
    return sides.map(even);
}

/** The shape of this screen, without the pixels that cost much and hardly show. */
export function autoSize() {
    const [width, height] = screenSize();
    const scale = Math.min(1, Math.sqrt(MAX_PIXELS / (width * height)));
    return [even(width * scale), even(height * scale)];
}

export function wantedSize() {
    // The host has chosen the size.
    if (guest || settings.resolution === 'server') return null;
    if (settings.resolution === 'auto') return autoSize();
    if (settings.resolution === 'screen') return screenSize();
    return settings.resolution.split('x').map(Number);
}
