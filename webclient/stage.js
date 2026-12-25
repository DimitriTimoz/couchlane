/* The stream and the menu over it. */

import { showInvitation } from './shared/invite.js';
import { FRAME_LIMITS, artwork } from './shared/library.js';
import * as gamepads from './gamepads.js';
import { nameOf, refreshSession, running, state } from './lobby.js';
import { Microphone } from './microphone.js';
import { $, attempt, button, screen, toast } from './page.js';
import { Player } from './player.js';
import { api, guest, guestLink, login, picture, playerOnly } from './server.js';
import { save, settings, wantedSize } from './settings.js';
import { shortcutOf } from './shortcuts.js';
import { TouchControls } from './touch.js';

let player = null;
let wakeLock = null;
let onEnded = () => {};
export const whenEnded = (callback) => { onEnded = callback; };
export const playing = () => Boolean(player);

export async function connect(item, before) {
    if (player) return;
    screen('stage');
    cover(item?.name || 'Connecting', item ? 'Connecting' : '', item);
    if (!playerOnly) {
        document.documentElement.requestFullscreen?.().then(() => window.screen.orientation?.lock?.('landscape')).catch(() => {});
    }
    // Fullscreen keeps shortcuts such as Escape or Ctrl+W for the game.
    navigator.keyboard?.lock?.().catch(() => {});
    navigator.wakeLock?.request('screen').then((lock) => { wakeLock = lock; }).catch(() => {});
    const current = player = new Player($('video'), {
        playing: () => { cover(null); showTouch(); showKeys(); if (settings.microphone && !guest) speak(true); },
        reconnecting: (attemptNumber, max) => cover('Reconnecting', `Attempt ${attemptNumber} of ${max}`),
        muted: () => { $('unmute').hidden = false; },
        ended: (message, kind) => { if (player === current) ended(message, kind); },
    });
    const size = wantedSize();
    if (size) {
        try {
            await api('POST', '/api/resize', { width: size[0], height: size[1], rate: settings.rate });
        } catch (error) {
            // The stream still works with the current size of the display.
            if (error.code !== 401) toast(error.message);
        }
    }
    if (player !== current) return;
    try {
        await before?.();
        await current.start({
            host: location.hostname.replace(/^\[|\]$/g, ''), port: Number(location.port) || 443,
            token: login.token, clipboard: !guest, settings, volume: settings.muted ? 0 : settings.volume,
        });
    } catch (error) {
        current.finish(error.refused ? error.message : `The stream could not start: ${error.message || error}`);
    }
}

let keysShown = false;
/** Without a controller, the keyboard of a guest is one. */
function showKeys() {
    if (keysShown || !gamepads.connected().some((pad) => pad.id === 'Keyboard')) return;
    keysShown = true;
    toast(`${gamepads.describeKeys()} ${settings.shortcuts.menu.label} opens the menu.`);
}

function cover(title, text, item) {
    $('cover').hidden = title === null;
    if (title === null) return;
    $('coverTitle').textContent = title;
    $('coverText').textContent = text;
    $('coverPicture').replaceChildren();
    if (item?.cover) {
        picture(artwork(item.id, 'cover')).then((url) => {
            const image = new Image();
            image.alt = '';
            image.src = url;
            $('coverPicture').replaceChildren(image);
        }).catch(() => {});
    }
}

function ended(message, kind) {
    player = null;
    microphone.stop();
    closeMenu();
    touch.hide();
    $('cursor').hidden = true;
    $('unmute').hidden = true;
    document.exitPointerLock?.();
    navigator.keyboard?.unlock?.();
    wakeLock?.release().catch(() => {});
    wakeLock = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    onEnded(message, kind);
}

// --- Controls on the screen --------------------------------------------------------------

const cursor = { x: 0, y: 0 };

/** The stream has no cursor: Kyber gives its picture to the browser, which shows none for a finger. */
function drawCursor(style, x, y) {
    const [, url, hotX = 0, hotY = 0] = style.match(/(url\(.*?\))(?:\s+(\d+)\s+(\d+))?/) || [];
    $('cursor').hidden = style === 'none';
    $('cursor').style.backgroundImage = url || '';
    $('cursor').style.transform = `translate(${x - hotX}px, ${y - hotY}px)`;
}

/** Kyber reads the mouse from the window. It gets the movement of the finger instead. */
function mouse({ type, dx = 0, dy = 0, button: pressed = 0, buttons = 0 }) {
    const canvas = $('video').firstElementChild;
    if (!canvas) return;
    const box = canvas.getBoundingClientRect();
    if (type === 'wheel') {
        canvas.dispatchEvent(new WheelEvent('wheel', { deltaX: dx * 2, deltaY: dy * 2, cancelable: true }));
        return;
    }
    if (type === 'move') {
        cursor.x = Math.max(0, Math.min(box.width - 1, cursor.x + dx));
        cursor.y = Math.max(0, Math.min(box.height - 1, cursor.y + dy));
    }
    const [clientX, clientY] = [box.left + cursor.x, box.top + cursor.y];
    drawCursor(canvas.style.cursor, clientX, clientY);
    window.dispatchEvent(new MouseEvent({ move: 'mousemove', down: 'mousedown', up: 'mouseup' }[type],
        { clientX, clientY, movementX: dx, movementY: dy, button: pressed, buttons }));
}

const touch = gamepads.options.touch = new TouchControls($('touchLayer'), {
    onMenu: () => toggleMenu(),
    onKeyboard: () => { if (!guest) typeText(); },
    onMouse: mouse,
    storage: {
        get: () => { try { return JSON.parse(localStorage.getItem('kyber-touch')); } catch { return null; } },
        set: (value) => { try { localStorage.setItem('kyber-touch', JSON.stringify(value)); } catch { /* Only for this time. */ } },
    },
});

function showTouch() {
    const physical = Array.from(gamepads.connected()).some((pad) => pad !== touch.pad && pad.id !== 'Keyboard');
    const chosen = guest && settings.touch === 'mouse' ? 'gamepad' : settings.touch;
    const wanted = chosen === 'auto' ? (matchMedia('(pointer: coarse)').matches && !physical ? 'gamepad' : 'off') : chosen;
    document.body.classList.toggle('touching', wanted !== 'off');
    $('cursor').hidden = true;
    gamepads.options.keyboard = guest && wanted === 'off';
    if (wanted === 'off') touch.hide();
    else touch.show(wanted);
    if (wanted === 'mouse') mouse({ type: 'move' });
}
window.addEventListener('gamepadconnected', () => { if (player) showTouch(); });
window.addEventListener('gamepaddisconnected', () => { if (player) showTouch(); });

// --- Menu ------------------------------------------------------------------------------------

const menuOpen = () => !$('menu').hidden;
const KEYS = [['Esc', ['escape']], ['Enter', ['enter']], ['Alt+Tab', ['alt', 'tab']], ['Alt+Enter', ['alt', 'enter']], ['F11', ['f11']]];
const QUALITY = [[0, 'Automatic'], [10_000_000, '10'], [20_000_000, '20'], [40_000_000, '40'], [80_000_000, '80 Mbps']];
const TOUCH = [['off', 'Off'], ['gamepad', 'Controller'], ['mouse', 'Trackpad']];

function choices(box, list, current, choose) {
    box.replaceChildren(...list.map(([value, label]) => {
        const node = button(label, () => { choose(value); });
        node.setAttribute('aria-pressed', String(value === current));
        return node;
    }));
}

function drawMenu() {
    const { session } = state;
    const app = running();
    $('menuTitle').textContent = guest ? 'Play together' : app ? nameOf(app) : 'Home screen';
    const minutes = Math.floor((session?.seconds || 0) / 60);
    const s = player?.stats();
    $('menuInfo').textContent = [app && `${Math.floor(minutes / 60) ? `${Math.floor(minutes / 60)} h ` : ''}${minutes % 60} min`,
        s?.fps && `${s.fps} fps`, s?.total && `${Math.round(s.total)} ms`, s?.bitrate && `${Math.round(s.bitrate / 1e6)} Mbps`].filter(Boolean).join(', ');
    $('menuHub').hidden = session?.view === 'hub' && !session?.menu;
    $('menuClose').hidden = !app || guest;
    $('menuClose').textContent = app ? `Close ${nameOf(app)}` : '';
    const video = session?.video || {};
    $('menuRecord').hidden = !app;
    $('menuRecord').textContent = video.recording ? 'Stop recording' : 'Record a video';
    const kept = session?.moment || {};
    $('menuMoment').hidden = !kept.available;
    $('menuMoment').disabled = kept.saving;
    // A moment has the last minute in it.
    $('menuReplay').hidden = !app || video.recording || !video.replay || kept.available;
    const windows = session?.windows || [];
    $('menuWindows').hidden = windows.length < 2;
    $('menuWindows').replaceChildren(...windows.map((w) => {
        const node = button(w.title || 'Untitled window', () => act('resume', { window: w.id }), 'k-btn window');
        node.setAttribute('aria-pressed', String(w.active));
        return node;
    }));
    const { performance: tuned } = session || {};
    $('menuPerformance').hidden = !tuned;
    if (tuned) {
        choices($('menuLimit'), FRAME_LIMITS, tuned.fps, (fps) => tune({ fps }));
        $('menuOverlay').setAttribute('aria-pressed', String(tuned.overlay));
    }
    // The server gives a guest no more than 15 Mbps.
    choices($('menuQuality'), guest ? [QUALITY[0], [5_000_000, '5'], [10_000_000, '10 Mbps']] : QUALITY, settings.bitrate, (value) => {
        settings.bitrate = value;
        $('bitrate').value = String(value);
        player?.setBitrate(value);
        save();
        drawMenu();
        $('menuQuality').querySelector('[aria-pressed="true"]')?.focus();
    });
    const controls = TOUCH.filter(([value]) => !guest || value !== 'mouse');
    choices($('menuTouch'), touch.visible ? [...controls, ['edit', 'Move the buttons']] : controls,
        touch.visible ? (touch.pad ? 'gamepad' : 'mouse') : 'off', (value) => {
            if (value !== 'edit') {
                settings.touch = value;
                $('touch').value = value;
                save();
                showTouch();
            } else touch.edit(true);
            closeMenu();
        });
    $('menuMute').textContent = settings.muted ? 'Sound on' : 'Mute';
    $('menuMicrophone').setAttribute('aria-pressed', String(microphone.on));
}
document.body.classList.toggle('guest', guest);
if (guest) $('menuDisconnect').textContent = 'Leave';

// --- Microphone ---

const microphone = new Microphone((message) => { toast(message); if (menuOpen()) drawMenu(); });

/** The choice is kept for the next game. */
async function speak(on) {
    if (!on) microphone.stop();
    else if (!await attempt(() => microphone.start())) return;
    if (!player) microphone.stop();
    settings.microphone = on;
    save();
    if (menuOpen()) drawMenu();
}

/** The frame limit and the measurements, which change at once in the game. */
async function tune(values) {
    await attempt(() => api('POST', '/api/library/performance', { id: state.session.app, ...values }));
    await refreshSession();
    drawMenu();
    if ('fps' in values) $('menuLimit').querySelector('[aria-pressed="true"]')?.focus();
}

function openMenu() {
    if (!player || menuOpen()) return;
    player.releaseKeys();
    gamepads.releaseKeys();
    gamepads.options.muted = true;
    document.exitPointerLock?.();
    $('menu').hidden = false;
    more(false);
    drawMenu();
    $('menuResume').focus();
    Promise.all([guest || refreshSession(), player?.readBitrate()]).then(() => { if (menuOpen()) drawMenu(); });
}

function closeMenu() {
    if (!menuOpen()) return;
    $('menu').hidden = true;
    document.activeElement?.blur();
    // The button that closed the menu must be released before the game sees it.
    const wait = () => {
        if (menuOpen()) return;
        if (gamepads.connected().some((pad) => pad.buttons.some((control) => control.pressed))) requestAnimationFrame(wait);
        else gamepads.options.muted = false;
    };
    wait();
}

const toggleMenu = () => (menuOpen() ? closeMenu() : openMenu());

async function act(action, values = {}) {
    if (await attempt(() => api('POST', '/api/session', { action, ...values }))) closeMenu();
}

async function typeText() {
    if (!player) return;
    player.releaseKeys();
    const muted = gamepads.options.muted;
    gamepads.options.muted = true;
    const title = 'Type or paste text';
    // A controller needs keys on the screen. Phones and computers have their own.
    const text = usedPad ? await window.couchlaneType({ title, action: 'Send' }) : await window.couchlaneAsk({ title, action: 'Send', input: '' });
    gamepads.options.muted = muted;
    if (text && await attempt(() => api('POST', '/api/text', { text }))) closeMenu();
}

$('menuResume').addEventListener('click', closeMenu);
$('menuHub').addEventListener('click', () => act('hub'));
$('menuType').addEventListener('click', typeText);
$('menuOverlay').addEventListener('click', () => tune({ overlay: !state.session.performance.overlay }));
$('menuMicrophone').addEventListener('click', () => speak(!microphone.on));
$('menuShot').addEventListener('click', async () => {
    if (await attempt(() => api('POST', '/api/captures', {}), 'The screenshot is in Moments')) closeMenu();
});
$('menuRecord').addEventListener('click', async () => {
    const enabled = !state.session?.video?.recording;
    if (await attempt(() => api('POST', '/api/session', { action: 'record', enabled }), enabled ? 'Recording' : 'The video will be in Moments shortly')) closeMenu();
});
$('menuReplay').addEventListener('click', async () => {
    if (await attempt(() => api('POST', '/api/session', { action: 'save-replay' }), 'The last minute will be in Moments shortly')) closeMenu();
});
$('menuMoment').addEventListener('click', async () => {
    if (!await attempt(() => api('POST', '/api/moments', {}))) return;
    toast('Saving this moment');
    closeMenu();
    // The video of what led to it takes a little longer than the game.
    for (let i = 0; i < 120; i += 1) {
        const kept = (await refreshSession())?.moment;
        if (kept && !kept.saving) {
            toast(kept.error || 'This moment is kept. Play or share it from Moments');
            return;
        }
        await new Promise((resolve) => setTimeout(resolve, 1000));
    }
});
function more(open) {
    $('menuRest').hidden = !open;
    $('menuMore').setAttribute('aria-expanded', String(open));
}
$('menuMore').addEventListener('click', () => {
    more($('menuRest').hidden);
    if (!$('menuRest').hidden) $('menuRest').scrollIntoView({ block: 'nearest' });
});
$('menuClose').addEventListener('click', async () => {
    if (await window.couchlaneAsk({ title: `Close ${nameOf(running())}?`, text: state.session.resumes ? 'It goes on from here the next time.' : 'Progress that is not saved will be lost.', action: 'Close', danger: true })) act('stop');
});
$('menuInvite').addEventListener('click', () => showInvitation({ api, guestLink }));
$('menuDisconnect').addEventListener('click', () => player?.stop());
$('menuFullscreen').addEventListener('click', () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen?.().then(() => navigator.keyboard?.lock?.()).catch(() => {});
    closeMenu();
});
$('menuStats').addEventListener('click', () => { setStats(!settings.stats); save(); });
$('menuKeys').append(...KEYS.map(([label, keys]) => button(label, async () => {
    if (await attempt(() => api('POST', '/api/keys', { keys }))) closeMenu();
})));

function applyVolume() {
    player?.setVolume(settings.muted ? 0 : settings.volume);
    save();
}
$('volume').value = Math.round(settings.volume * 100);
$('volume').addEventListener('input', () => {
    settings.volume = Number($('volume').value) / 100;
    settings.muted = false;
    $('menuMute').textContent = 'Mute';
    applyVolume();
});
$('menuMute').addEventListener('click', () => {
    settings.muted = !settings.muted;
    $('menuMute').textContent = settings.muted ? 'Sound on' : 'Mute';
    applyVolume();
});
$('coverCancel').addEventListener('click', () => player?.stop());
$('unmute').addEventListener('click', () => {
    $('unmute').hidden = true;
    player?.unmute()?.catch(() => toast('The sound could not start.'));
});
$('menu').addEventListener('click', (event) => { if (event.target === $('menu')) closeMenu(); });

// --- Keyboard and controller in the menu --------------------------------------------------------

const dialogOpen = () => document.querySelector('dialog[open]');

/** Move to the control in that direction, the way the menu looks and not the way it is written. */
function move(dx, dy) {
    const root = dialogOpen() || $('menu');
    const from = document.activeElement;
    const box = from.getBoundingClientRect();
    let best = null;
    let bestScore = Infinity;
    for (const node of root.querySelectorAll('button, input, select')) {
        if (node === from || node.disabled || !node.offsetParent) continue;
        const other = node.getBoundingClientRect();
        const along = dx ? (other.left - box.left) * dx : (other.top - box.top) * dy;
        const across = dx ? Math.abs(other.top - box.top) : Math.abs(other.left - box.left);
        if (along < 4 || (dx && across > box.height / 2)) continue;
        const score = along * (dy ? 4 : 1) + across;
        if (score < bestScore) [best, bestScore] = [node, score];
    }
    best?.focus();
    best?.scrollIntoView({ block: 'nearest' });
}

function direction(dx, dy) {
    const range = document.activeElement;
    if (dx && range === $('volume')) {
        range.value = Number(range.value) + dx * 5;
        range.dispatchEvent(new Event('input'));
    } else move(dx, dy);
}

const ARROWS = { ArrowDown: [0, 1], ArrowUp: [0, -1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] };
let usedPad = false;
let shortcutKey = null;

/** Only the menu is for guests too. */
async function runShortcut(action) {
    if (action === 'menu') toggleMenu();
    else if (action === 'stats') $('menuStats').click();
    else if (action === 'mute') {
        $('menuMute').click();
        toast(settings.muted ? 'The sound is off' : 'The sound is on');
    } else if (guest) return;
    else if (action === 'moment') {
        if ((await refreshSession())?.moment?.available) $('menuMoment').click();
        else toast('Moments can only be saved in console games');
    } else if (action === 'shot') $('menuShot').click();
    else if (action === 'record') {
        // It may have been changed somewhere else.
        await refreshSession();
        $('menuRecord').click();
    } else if (action === 'microphone') {
        await speak(!microphone.on);
        toast(microphone.on ? 'The microphone is on' : 'The microphone is off');
    }
}
// Registered on the window in the capture phase, so it runs before the stream's own listeners.
for (const type of ['keydown', 'keyup']) {
    window.addEventListener(type, (event) => {
        if (!player) return;
        usedPad = false;
        const action = type === 'keydown' ? shortcutOf(event) : null;
        // A modifier can be released before the key.
        if (action || (type === 'keyup' && event.code === shortcutKey)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            shortcutKey = action ? event.code : null;
            if (action && !event.repeat && !dialogOpen()) runShortcut(action);
            return;
        }
        if (dialogOpen()) {
            // The dialog works with it, the stream must not. The dialog itself listens in the page.
            if (!event.target.closest?.('dialog')) event.stopImmediatePropagation();
            return;
        }
        if (!menuOpen() && $('cover').hidden) {
            if (gamepads.pressKey(event.code, type === 'keydown')) event.preventDefault();
            return;
        }
        event.stopImmediatePropagation();
        if (type === 'keyup' || !menuOpen()) return;
        if (event.key === 'Escape') closeMenu();
        else if (ARROWS[event.key]) direction(...ARROWS[event.key]);
        else return;
        event.preventDefault();
    }, true);
    // Kyber listens on the document: what is typed in a dialog stops here.
    document.body.addEventListener(type, (event) => { if (player && event.target.closest?.('dialog')) event.stopPropagation(); });
}
// Clicks on the controls of this page are not for the game.
const POINTER = ['mousedown', 'mouseup', 'mousemove', 'pointerdown', 'pointerup', 'pointermove', 'click', 'wheel', 'contextmenu'];
for (const node of [$('menu'), $('cover'), $('unmute'), $('touchLayer')]) {
    for (const type of POINTER) node.addEventListener(type, (event) => event.stopPropagation(), { passive: true });
}
for (const type of POINTER) {
    document.body.addEventListener(type, (event) => { if (player && event.target.closest?.('dialog')) event.stopPropagation(); }, { passive: true });
}

const HOLD = 1000;
let holdSince = 0;
let padWait = 0;
let hadPad = false;

function readPads(now) {
    requestAnimationFrame(readPads);
    if (!player) return;
    if (!(hadPad ||= gamepads.connected().length > 0)) return;
    if (gamepads.guideHeld(now)) toggleMenu();
    const pads = gamepads.connected();
    if (pads.some((pad) => pad.buttons[8]?.pressed && pad.buttons[9]?.pressed)) {
        holdSince ||= now;
        if (holdSince > 0 && now - holdSince > HOLD) {
            toggleMenu();
            holdSince = -1;
        }
    } else holdSince = 0;
    if (menuOpen() || dialogOpen()) menuPad(pads, now);
}

function menuPad(pads, now) {
    const down = (i) => pads.some((pad) => pad.buttons[i]?.pressed);
    const axis = (i) => pads.map((pad) => pad.axes[i] || 0).find((value) => Math.abs(value) > 0.6) || 0;
    const [accept, back] = settings.nintendo ? [1, 0] : [0, 1];
    const y = Math.sign(axis(1)) || (down(13) ? 1 : down(12) ? -1 : 0);
    const x = Math.sign(axis(0)) || (down(15) ? 1 : down(14) ? -1 : 0);
    const shortcut = [[2, 'close'], [3, 'options'], [4, 'previous'], [5, 'next'], [9, 'start']].find(([i]) => down(i))?.[1];
    if (!y && !x && !down(accept) && !down(back) && !shortcut) { padWait = 0; return; }
    if (now < padWait) return;
    usedPad = true;
    padWait = now + (padWait ? 110 : 300);
    const dialog = dialogOpen();
    if (y) direction(0, y);
    else if (x) direction(x, 0);
    else if (shortcut) {
        dialog?.command?.(shortcut);
    } else {
        padWait = Infinity;
        if (!down(back)) document.activeElement?.click();
        else if (dialog) dialog.close();
        else closeMenu();
    }
}
requestAnimationFrame(readPads);

// --- Statistics ----------------------------------------------------------------------------

let statsTimer;
let load = '';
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
            player.readBitrate();
            if (!guest) api('GET', '/api/telemetry').then(({ gpu, cpu_load: cpu }) => {
                load = [gpu?.gpu_load != null && `GPU ${Math.round(gpu.gpu_load)}%`,
                    gpu?.gpu_temp != null && `${Math.round(gpu.gpu_temp)} C`, cpu != null && `CPU ${cpu}%`].filter(Boolean).join('  ');
            }).catch(() => {});
        }
        ticks += 1;
        $('stats').textContent = [
            `${s.fps} fps`, s.size ? s.size.join(' x ') : '', `${Math.round(s.bitrate / 1e6)} Mbps${settings.bitrate ? '' : ' auto'}`,
            `delay ${ms(s.total)} (server ${ms(s.encode)}, network ${ms(s.network)}, this device ${ms(s.decode)})`, load,
        ].filter(Boolean).join('   ');
    }, 1000);
}
setStats(settings.stats);
