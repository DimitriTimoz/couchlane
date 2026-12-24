/*
 * The web client: login, settings, stream and in-game menu.
 *
 * The desktop client opens this page as a bare player: "#player=1&token=..." skips the
 * login and the settings, which the desktop client already has, and the page closes
 * when the stream ends.
 */

import { Player, videoCodecs } from './player.js';
import * as gamepads from './gamepads.js';

const $ = (id) => document.getElementById(id);
const handed = new URLSearchParams(location.hash.slice(1));
if (location.hash) history.replaceState(null, '', location.pathname);
const playerOnly = handed.get('player') === '1';

// --- Storage ------------------------------------------------------------------

function load(key, fallback) {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
}

// Versions up to 1.0.5 kept the password itself.
for (const key of ['kyber_auth_user', 'kyber_auth_pass', 'kyber_web_settings', 'kyber_controller_layout', 'kyber_stream_volume']) {
    localStorage.removeItem(key);
}

const settings = {
    resolution: 'screen', rate: 60, bitrate: 40_000_000, codec: 'h264', transport: 'quic',
    nintendo: false, volume: 1, stats: false, ...load('kyber-settings', {}),
};
if (playerOnly) {
    for (const [name, value] of handed) {
        if (['rate', 'bitrate'].includes(name) && Number(value) > 0) settings[name] = Number(value);
        else if (['resolution', 'codec', 'transport'].includes(name)) settings[name] = value;
        else if (['stats', 'nintendo'].includes(name)) settings[name] = value === '1';
    }
}

function save() {
    if (!playerOnly) localStorage.setItem('kyber-settings', JSON.stringify(settings));
}

let login = playerOnly ? { token: handed.get('token') || '', user: '' }
    : load('kyber-login', null) || JSON.parse(sessionStorage.getItem('kyber-login') || 'null');

function remember(value, keep) {
    login = value;
    localStorage.removeItem('kyber-login');
    sessionStorage.removeItem('kyber-login');
    if (value) (keep ? localStorage : sessionStorage).setItem('kyber-login', JSON.stringify(value));
}

// --- Server ---------------------------------------------------------------------

// Behind a proxy everything shares one address. Otherwise the control API is on its own port.
const apiBase = location.port && !['80', '443'].includes(location.port)
    ? `${location.protocol}//${location.hostname}:${handed.get('control') || 8081}` : location.origin;

class ApiError extends Error {
    constructor(message, code) {
        super(message);
        this.code = code;
        this.refused = code > 0 && code < 500 && code !== 429;
    }
}

async function request(method, path, { body, raw, signal } = {}) {
    const headers = {};
    if (login?.token) headers.Authorization = `Bearer ${login.token}`;
    if (body) headers['Content-Type'] = 'application/json';
    let response;
    try {
        response = await fetch(apiBase + path, {
            method, headers, signal, cache: 'no-store', body: raw || (body && JSON.stringify(body)),
        });
    } catch (error) {
        if (signal?.aborted) throw error;
        throw new ApiError('The control service of the server cannot be reached.', 0);
    }
    const answer = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== '/api/auth/login') {
        logout('Your session has expired. Log in again.');
    }
    if (!response.ok) throw new ApiError(answer.error || `The server answered ${response.status}`, response.status);
    return answer;
}

const api = (method, path, body) => request(method, path, { body });

// --- Screens ----------------------------------------------------------------------

function screen(name) {
    for (const id of ['login', 'lobby', 'stage', 'over']) $(id).hidden = id !== name;
}

function logout(message = '') {
    if (playerOnly) {
        finished(message || 'The session has ended.');
        return;
    }
    remember(null);
    player?.stop();
    $('loginError').textContent = message;
    screen('login');
    $('user').focus();
}

$('loginForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = event.submitter || $('loginForm').querySelector('.primary');
    submit.disabled = true;
    $('loginError').textContent = '';
    try {
        const keep = $('remember').checked;
        const answer = await api('POST', '/api/auth/login', {
            user: $('user').value.trim(), password: $('password').value, remember: keep,
        });
        $('password').value = '';
        remember(answer, keep);
        loadApps().then(refreshSession).catch(() => {});
        lobby();
    } catch (error) {
        $('loginError').textContent = error.message;
        if (error.code === 0 && location.protocol === 'https:') {
            // Browsers accept a self-signed certificate for one port at a time.
            const link = document.createElement('a');
            link.href = `${apiBase}/api/health`;
            link.target = '_blank';
            link.rel = 'noopener';
            link.textContent = 'Open it once to accept its certificate';
            $('loginError').append(' ', link, ', then try again.');
        }
    } finally {
        submit.disabled = false;
    }
});

function lobby(message = '') {
    screen('lobby');
    $('lobbyError').textContent = message;
    $('userName').textContent = login.user;
    api('GET', '/api/system').then((info) => {
        $('serverName').textContent = info.hostname;
        $('serverInfo').textContent = [info.gpu, info.accelerated ? '' : 'software rendering', info.encoder && `${info.encoder} encoder`]
            .filter(Boolean).join(', ');
    }).catch((error) => { if (error.code !== 401) $('lobbyError').textContent = error.message; });
    refreshSession();
}

let session = null;
async function refreshSession() {
    session = await api('GET', '/api/session').catch(() => null);
    const running = session?.app && session.state !== 'stopping';
    $('running').textContent = running ? `${appName(session.app)} is running.` : '';
    $('connect').textContent = running ? 'Resume' : 'Play';
    $('menuClose').hidden = !session?.app;
    $('menuClose').textContent = session?.app ? `Close ${appName(session.app)}` : '';
    $('menuHub').hidden = session?.view === 'hub';
}

let apps = {};
const appName = (id) => apps[id] || id;
async function loadApps() {
    const { items } = await api('GET', '/api/launchers');
    apps = Object.fromEntries(items.map((item) => [item.id, item.name]));
}

// --- Settings ------------------------------------------------------------------------

function screenSize() {
    const ratio = window.devicePixelRatio || 1;
    const even = (value) => 2 * Math.round(value * ratio / 2);
    return [even(window.screen.width), even(window.screen.height)];
}

function bindSettings() {
    const [width, height] = screenSize();
    $('resolution').options[0].textContent = `This screen (${width} x ${height})`;
    for (const name of ['resolution', 'rate', 'bitrate', 'codec', 'transport']) {
        const field = $(name);
        field.value = String(settings[name]);
        if (!field.value) field.selectedIndex = 0;
        field.addEventListener('change', () => {
            settings[name] = typeof settings[name] === 'number' ? Number(field.value) : field.value;
            save();
        });
    }
    $('nintendo').checked = settings.nintendo;
    $('nintendo').addEventListener('change', () => {
        settings.nintendo = gamepads.options.nintendo = $('nintendo').checked;
        save();
    });
    gamepads.options.nintendo = settings.nintendo;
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

function showPads() {
    const pads = gamepads.connected();
    $('pads').textContent = pads.length ? pads.map((pad) => pad.id.replace(/\s*\(.*\)$/, '')).join(', ')
        : 'None. Connect one and press any button.';
}

// --- Stream ----------------------------------------------------------------------------

let player = null;
let wakeLock = null;

async function connect() {
    if (player) return;
    screen('stage');
    cover('Connecting', '');
    if (!playerOnly) document.documentElement.requestFullscreen?.().catch(() => {});
    // Fullscreen keeps shortcuts such as Escape or Ctrl+W for the game.
    navigator.keyboard?.lock?.().catch(() => {});
    navigator.wakeLock?.request('screen').then((lock) => { wakeLock = lock; }).catch(() => {});
    const current = player = new Player($('video'), {
        playing: () => cover(null),
        reconnecting: (attempt, max) => cover('Reconnecting', `Attempt ${attempt} of ${max}`),
        muted: () => { $('unmute').hidden = false; },
        ended: (message, kind) => { if (player === current) ended(message, kind); },
    });
    if (settings.resolution !== 'server') {
        const [width, height] = settings.resolution === 'screen' ? screenSize() : settings.resolution.split('x').map(Number);
        try {
            await api('POST', '/api/resize', { width, height, rate: settings.rate });
        } catch (error) {
            // The stream still works with the current size of the display.
            if (error.code !== 401) toast(error.message);
        }
    }
    if (player !== current) return;
    try {
        await current.start({
            host: location.hostname.replace(/^\[|\]$/g, ''), port: Number(location.port) || 443,
            token: login.token, settings, volume: settings.volume,
        });
    } catch (error) {
        current.finish(`The stream could not start: ${error.message || error}`);
    }
}

function cover(title, text) {
    $('cover').hidden = title === null;
    if (title === null) return;
    $('coverTitle').textContent = title;
    $('coverText').textContent = text;
}

function ended(message, kind) {
    player = null;
    closeMenu();
    $('unmute').hidden = true;
    document.exitPointerLock?.();
    navigator.keyboard?.unlock?.();
    wakeLock?.release().catch(() => {});
    wakeLock = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    if (playerOnly) finished(message);
    else if (kind === 'login') logout(message);
    else if (login) lobby(message || '');
}

/** The bare player gives control back to the desktop client. */
function finished(message) {
    if (!message) window.close();
    screen('over');
    $('overText').textContent = message || 'You can close this window and return to Kyber Gaming.';
    $('overRetry').hidden = !message;
}

let toastTimer;
function toast(text) {
    $('toast').textContent = text;
    $('toast').hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { $('toast').hidden = true; }, 6000);
}

// --- In-game menu -------------------------------------------------------------------------

const menuOpen = () => !$('menu').hidden;

function openMenu() {
    if (!player || menuOpen()) return;
    player.releaseKeys();
    gamepads.options.muted = true;
    document.exitPointerLock?.();
    refreshSession();
    $('menu').hidden = false;
    $('menuResume').focus();
}

function closeMenu() {
    if (!menuOpen()) return;
    $('menu').hidden = true;
    document.activeElement?.blur();
    // The button that closed the menu must be released before the game sees it.
    const wait = () => {
        if (menuOpen()) return;
        if (gamepads.connected().some((pad) => pad.buttons.some((button) => button.pressed))) requestAnimationFrame(wait);
        else gamepads.options.muted = false;
    };
    wait();
}

const toggleMenu = () => (menuOpen() ? closeMenu() : openMenu());

async function act(action) {
    try {
        await api('POST', '/api/session', { action });
        closeMenu();
    } catch (error) {
        toast(error.message);
    }
}

$('menuResume').addEventListener('click', closeMenu);
$('menuHub').addEventListener('click', () => act('hub'));
$('menuClose').addEventListener('click', () => act('stop'));
$('menuDisconnect').addEventListener('click', () => player?.stop());
$('menuFullscreen').addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen().then(() => navigator.keyboard?.lock?.()).catch(() => {});
    closeMenu();
});
$('menuStats').addEventListener('click', () => { setStats(!settings.stats); save(); });
$('volume').addEventListener('input', () => {
    settings.volume = Number($('volume').value) / 100;
    player?.setVolume(settings.volume);
    save();
});
$('coverCancel').addEventListener('click', () => player?.stop());
$('unmute').addEventListener('click', () => {
    $('unmute').hidden = true;
    player?.unmute()?.catch(() => toast('The sound could not start.'));
});
$('menu').addEventListener('click', (event) => { if (event.target === $('menu')) closeMenu(); });

function moveInMenu(step) {
    const nodes = [...$('menu').querySelectorAll('button, input')].filter((node) => !node.hidden);
    const at = nodes.indexOf(document.activeElement);
    nodes[(at + step + nodes.length) % nodes.length].focus();
}

function changeVolume(step) {
    if (document.activeElement !== $('volume')) return;
    $('volume').value = Number($('volume').value) + step;
    $('volume').dispatchEvent(new Event('input'));
}

// Registered on the window in the capture phase, so it runs before the stream's own listeners.
for (const type of ['keydown', 'keyup']) {
    window.addEventListener(type, (event) => {
        if (!player) return;
        if (event.key === 'F10') {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (type === 'keydown' && !event.repeat) toggleMenu();
            return;
        }
        if (!menuOpen() && $('cover').hidden) return;
        event.stopImmediatePropagation();
        if (type === 'keyup' || !menuOpen()) return;
        if (event.key === 'Escape') closeMenu();
        else if (event.key === 'ArrowDown') moveInMenu(1);
        else if (event.key === 'ArrowUp') moveInMenu(-1);
        else return;
        event.preventDefault();
    }, true);
}
// Clicks on the controls of this page are not for the game.
for (const node of [$('menu'), $('cover'), $('unmute')]) {
    for (const type of ['mousedown', 'mouseup', 'mousemove', 'pointerdown', 'pointerup', 'pointermove', 'click', 'wheel', 'contextmenu']) {
        node.addEventListener(type, (event) => event.stopPropagation(), { passive: true });
    }
}

const HOLD = 1000;
let holdSince = 0;
let guideHeld = false;
let padWait = 0;
function readPads(now) {
    if (player) {
        const pads = gamepads.connected();
        const down = (i) => pads.some((pad) => pad.buttons[i]?.pressed);
        const guide = down(16);
        if (guide && !guideHeld) toggleMenu();
        guideHeld = guide;
        if (pads.some((pad) => pad.buttons[8]?.pressed && pad.buttons[9]?.pressed)) {
            holdSince ||= now;
            if (holdSince > 0 && now - holdSince > HOLD) {
                toggleMenu();
                holdSince = -1;
            }
        } else holdSince = 0;
        if (menuOpen()) menuPad(pads, down, now);
    }
    requestAnimationFrame(readPads);
}

function menuPad(pads, down, now) {
    const axis = (i) => pads.map((pad) => pad.axes[i] || 0).find((value) => Math.abs(value) > 0.6) || 0;
    const [accept, back] = settings.nintendo ? [1, 0] : [0, 1];
    const y = axis(1) || (down(13) ? 1 : down(12) ? -1 : 0);
    const x = axis(0) || (down(15) ? 1 : down(14) ? -1 : 0);
    const pressed = y || x || down(accept) || down(back);
    if (!pressed) { padWait = 0; return; }
    if (now < padWait) return;
    padWait = now + 200;
    if (y) moveInMenu(Math.sign(y));
    else if (x) changeVolume(Math.sign(x) * 5);
    else {
        padWait = Infinity;
        if (down(back)) closeMenu();
        else document.activeElement?.click();
    }
}

// --- Statistics ----------------------------------------------------------------------------

let statsTimer;
let load3s = '';
function setStats(on) {
    settings.stats = on;
    $('menuStats').setAttribute('aria-pressed', String(on));
    $('stats').hidden = !on;
    clearInterval(statsTimer);
    if (!on) return;
    let ticks = 0;
    statsTimer = setInterval(() => {
        if (!player) return;
        const ms = (value) => (value === null ? '-' : `${Math.max(0, value).toFixed(0)} ms`);
        const s = player.stats();
        if (ticks % 3 === 0) {
            api('GET', '/api/telemetry').then(({ gpu, cpu_load: cpu }) => {
                load3s = [gpu?.gpu_load != null && `GPU ${Math.round(gpu.gpu_load)}%`,
                    gpu?.gpu_temp != null && `${Math.round(gpu.gpu_temp)} C`, cpu != null && `CPU ${cpu}%`].filter(Boolean).join('  ');
            }).catch(() => {});
        }
        ticks += 1;
        $('stats').textContent = [
            `${s.fps} fps`, s.size ? s.size.join(' x ') : '',
            `delay ${ms(s.total)} (server ${ms(s.encode)}, network ${ms(s.network)}, this device ${ms(s.decode)})`, load3s,
        ].filter(Boolean).join('   ');
    }, 1000);
}

// --- ROM library ------------------------------------------------------------------------------

let library;
$('openLibrary').addEventListener('click', () => {
    library ??= new window.RomManager($('roms'), {
        api,
        sendChunk: (query, blob, signal) => request('POST', `/api/roms/upload_chunk?${new URLSearchParams(query)}`, { raw: blob, signal }),
        async download(path, name) {
            const { url } = await api('POST', '/api/roms/download_ticket', { path });
            const link = document.createElement('a');
            link.href = apiBase + url;
            link.download = name;
            link.click();
        },
    });
    $('library').showModal();
    library.open();
});
$('libraryClose').addEventListener('click', () => $('library').close());
window.addEventListener('beforeunload', (event) => { if (library?.upload) event.preventDefault(); });

// --- Start --------------------------------------------------------------------------------------

$('connect').addEventListener('click', connect);
$('logout').addEventListener('click', () => logout());
$('overRetry').addEventListener('click', connect);
window.addEventListener('gamepadconnected', showPads);
window.addEventListener('gamepaddisconnected', showPads);
$('volume').value = Math.round(settings.volume * 100);
bindSettings();
showPads();
setStats(settings.stats);
requestAnimationFrame(readPads);

if (playerOnly) {
    if (login.token) connect();
    else finished('This window must be opened from the Kyber Gaming application.');
} else if (login?.token) {
    lobby();
    loadApps().then(refreshSession).catch(() => {});
} else {
    screen('login');
}
