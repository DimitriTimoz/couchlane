/* The lobby of the web client, and the settings of this device. */

import { createLobby } from './shared/lobby.js';
import * as gamepads from './gamepads.js';
import { $ } from './page.js';
import { videoCodecs } from './player.js';
import { address, api, download, guestLink, momentLink, picture, request } from './server.js';
import { autoSize, save, screenSize, settings } from './settings.js';
import { shortcutList } from './shortcuts.js';

let connect;

const lobby = createLobby($('lobby'), {
    api, picture,
    sendChunk: (query, blob, signal) => request('POST', `/api/roms/upload_chunk?${new URLSearchParams(query)}`, { raw: blob, signal }),
    downloadFile: (path, name) => download('/api/roms/download_ticket', { path }, name),
    download: (item) => download(...item.ticket, item.fileName),
    address, guestLink, momentLink,
    connect: (item, before) => connect(item, before),
    deviceSettings: $('deviceSettings').content,
    onSettings: showPads,
    onSystem: (info) => { document.title = info.hostname; follow(info.version); },
});
export const { state, nameOf, running, refreshSession, open } = lobby;

/** After an update of the server, load its new pages. A browser may have kept some of the old files. */
async function follow(version) {
    const before = localStorage.getItem('kyber-version');
    if (before === version || lobby.uploading() || $('lobby').hidden) return;
    localStorage.setItem('kyber-version', version);
    if (!before) return;
    const files = performance.getEntriesByType('resource').map((entry) => entry.name.split('#')[0])
        .filter((url) => url.startsWith(new URL('.', location.href).href));
    await Promise.allSettled([location.pathname, ...new Set(files)].map((url) => fetch(url, { cache: 'reload' })));
    if (!lobby.uploading() && !$('lobby').hidden) location.reload();
}

window.addEventListener('beforeunload', (event) => { if (lobby.uploading()) event.preventDefault(); });

function bindSettings() {
    const text = ([width, height]) => `${width} x ${height}`;
    $('resolution').options[0].textContent = `Automatic (${text(autoSize())})`;
    $('resolution').options[1].textContent = `Every pixel of this screen (${text(screenSize())})`;
    for (const name of ['resolution', 'rate', 'bitrate', 'codec', 'transport', 'touch']) {
        const field = $(name);
        field.value = String(settings[name]);
        if (!field.value) field.selectedIndex = 0;
        field.addEventListener('change', () => {
            settings[name] = typeof settings[name] === 'number' ? Number(field.value) : field.value;
            save();
        });
    }
    $('nintendo').checked = gamepads.options.nintendo = settings.nintendo;
    $('nintendo').addEventListener('change', () => {
        settings.nintendo = gamepads.options.nintendo = $('nintendo').checked;
        save();
    });
    videoCodecs().then((found) => {
        const hevc = $('codec').querySelector('[value="hevc"]');
        const names = Object.keys(found);
        if (names.length && !names.some((name) => /hevc|h\.?265/.test(name))) {
            hevc.disabled = true;
            hevc.textContent = 'HEVC (not supported by this browser)';
            if (settings.codec === 'hevc') $('codec').value = settings.codec = 'h264';
        }
    }).catch(() => {});
}

export function showPads() {
    const pads = gamepads.connected();
    $('pads').textContent = pads.length ? pads.map((pad) => pad.id.replace(/\s*\(.*\)$/, '')).join(', ')
        : 'None. Connect one and press any button.';
}

/** ``connect(item, before)`` opens the stream, after ``before`` has run. */
export function setup(onConnect) {
    connect = onConnect;
    const logout = document.createElement('button');
    logout.className = 'k-btn';
    logout.type = 'button';
    logout.id = 'logout';
    logout.textContent = 'Log out';
    $('lobby').querySelector('header').append(logout);
    bindSettings();
    shortcutList($('shortcuts'));
}
