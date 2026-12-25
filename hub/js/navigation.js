/*
 * One way to move through every screen. The controller, the keyboard and the wheel become
 * the same commands, and the focus of the browser moves to the nearest control in that
 * direction, so a new screen needs no code of its own.
 */

import { sound } from './ui.js';

const CONTROLS = 'button, input, select, [tabindex]';
const layers = [];

/** The layer that receives the commands. Each has: root, back(), command(name). */
export const current = () => {
    const dialog = document.querySelector('dialog[open]');
    return dialog ? { root: dialog, back: () => dialog.close(), command: (name) => dialog.command?.(name) } : layers.at(-1);
};

export function open(layer) {
    layer.before = document.activeElement;
    layers.push(layer);
    document.body.dataset.layer = layer.name || '';
}

export function close(layer) {
    const at = layers.indexOf(layer);
    if (at < 0) return;
    layers.splice(at, 1);
    document.body.dataset.layer = layers.at(-1)?.name || '';
    if (layer.before?.isConnected && layer.before !== document.body) focus(layer.before, true);
    else layers.at(-1)?.restore?.();
}

export const isOpen = (layer) => layers.includes(layer);

function controls(root) {
    return [...root.querySelectorAll(CONTROLS)].filter((node) => !node.disabled && node.offsetParent && node.tabIndex >= -1
        && !node.closest('[data-skip]'));
}

export function focus(node, quiet = false) {
    if (!node) return;
    node.focus({ preventScroll: true });
    const row = node.closest('[data-row]');
    if (row) row.remembered = node;
    const block = node.closest('.rows') ? 'start' : node.closest('[data-page]') ? 'center' : 'nearest';
    node.scrollIntoView({ block, inline: 'center', behavior: quiet ? 'instant' : 'smooth' });
}

export function focusFirst(root, quiet = true) {
    focus(root.querySelector('[data-first]:not([disabled])') || controls(root)[0], quiet);
}

function nearest(from, nodes, name) {
    const horizontal = name === 'left' || name === 'right';
    const sign = name === 'right' || name === 'down' ? 1 : -1;
    const box = from.getBoundingClientRect();
    let best = null;
    let bestScore = Infinity;
    for (const node of nodes) {
        if (node === from) continue;
        const other = node.getBoundingClientRect();
        const middle = (rect) => (horizontal ? rect.left + rect.width / 2 : rect.top + rect.height / 2);
        const along = (middle(other) - middle(box)) * sign;
        if (along < 4) continue;
        const overlap = horizontal ? Math.min(box.bottom, other.bottom) - Math.max(box.top, other.top)
            : Math.min(box.right, other.right) - Math.max(box.left, other.left);
        // To the side, only what is on the same line counts.
        if (horizontal && overlap <= 0) continue;
        const across = overlap > 0 ? 0 : -overlap;
        const score = along + across * 2.5 + (horizontal ? 0 : Math.abs(other.left - box.left) * 0.02);
        if (score < bestScore) [best, bestScore] = [node, score];
    }
    return best;
}

function move(layer, name) {
    const nodes = controls(layer.root);
    const from = document.activeElement;
    if (!nodes.includes(from)) return focusFirst(layer.root, false);
    // Inside a list that scrolls, what is scrolled away still comes before the rest of the page.
    const area = from.closest('[data-page]');
    let next = (area && nearest(from, nodes.filter((node) => area.contains(node)), name)) || nearest(from, nodes, name);
    const row = next?.closest('[data-row]');
    // A row that was left comes back where it was.
    if (row && (name === 'up' || name === 'down') && row !== from.closest('[data-row]')
        && row.remembered?.isConnected && nodes.includes(row.remembered)) next = row.remembered;
    if (next) {
        focus(next);
        sound('move');
    }
    return undefined;
}

export function run(name) {
    const layer = current();
    if (!layer || layer.command?.(name)) return;
    const active = document.activeElement;
    if (name === 'back') {
        sound('back');
        layer.back?.();
    } else if (name === 'accept') {
        if (layer.root.contains(active)) active.click();
        else focusFirst(layer.root, false);
    } else if (active?.type === 'range' && (name === 'left' || name === 'right')) {
        active[name === 'right' ? 'stepUp' : 'stepDown']();
        active.dispatchEvent(new Event('input', { bubbles: true }));
    } else if (active?.step && (name === 'left' || name === 'right')) {
        active.step(name === 'right' ? 1 : -1);
        sound('move');
    } else if (['left', 'right', 'up', 'down'].includes(name)) move(layer, name);
}

// --- Keyboard ---------------------------------------------------------------------

const KEYS = {
    ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down', Enter: 'accept', Escape: 'back',
    Delete: 'close', PageUp: 'jumpBack', PageDown: 'jump', ContextMenu: 'options', F2: 'options', '/': 'search',
};
let padUsed = false;
let onDevice = () => {};
export function whenDeviceChanges(callback) { onDevice = callback; }
export const usesPad = () => padUsed;

// The ring around the selected control only bothers somebody who points with a mouse.
for (const event of ['mousemove', 'pointerdown']) window.addEventListener(event, ({ movementX, movementY }) => {
    if (event === 'pointerdown' || movementX || movementY) document.body.classList.add('mouse');
}, { passive: true });

function device(isPad) {
    document.body.classList.remove('mouse');
    if (padUsed === isPad) return;
    padUsed = isPad;
    document.body.classList.toggle('pad', isPad);
    onDevice();
}

window.addEventListener('keydown', (event) => {
    device(false);
    if (event.defaultPrevented) return;
    const typing = event.target.matches?.('input:not([type=range]):not([type=checkbox])');
    let name = KEYS[event.key];
    if (event.key === 'Tab') name = event.shiftKey ? 'previous' : 'next';
    if (typing && !['ArrowUp', 'ArrowDown', 'Escape'].includes(event.key)) return;
    if (!name || (event.repeat && !['left', 'right', 'up', 'down'].includes(name))) return;
    event.preventDefault();
    run(name);
});

// --- Controllers ----------------------------------------------------------------------

const BUTTONS = {
    0: 'accept', 1: 'back', 2: 'close', 3: 'options', 4: 'previous', 5: 'next', 6: 'jumpBack', 7: 'jump', 8: 'search', 9: 'start',
    12: 'up', 13: 'down', 14: 'left', 15: 'right',
};
const REPEATED = new Set(['left', 'right', 'up', 'down']);
let held = new Map();
// A button held while the game was left must be released before it acts here.
let armed = false;
let active = () => true;
// Chrome only shows a controller to the page with its first press. After this long, that press
// is meant for the hub.
const QUIET = 500;
let quiet = null;

function readPads() {
    const pressed = new Set();
    for (const pad of navigator.getGamepads()) {
        if (!pad?.connected) continue;
        pad.buttons.forEach((control, i) => { if (control.pressed && BUTTONS[i]) pressed.add(BUTTONS[i]); });
        const [x = 0, y = 0] = pad.axes;
        if (Math.max(Math.abs(x), Math.abs(y)) > 0.6) {
            pressed.add(Math.abs(x) > Math.abs(y) ? (x > 0 ? 'right' : 'left') : (y > 0 ? 'down' : 'up'));
        }
    }
    if (document.hidden || !active() || !armed) {
        const calm = !document.hidden && active() && pressed.size === 0;
        quiet = calm ? quiet ?? performance.now() : null;
        armed = calm && ([...navigator.getGamepads()].some(Boolean) || performance.now() - quiet > QUIET);
        held.clear();
        return;
    }
    if (pressed.size) device(true);
    const now = performance.now();
    for (const name of pressed) {
        const entry = held.get(name);
        if (!entry) {
            held.set(name, { until: now + 340, count: 0 });
            run(name);
        } else if (REPEATED.has(name) && now > entry.until) {
            // Long lists go faster the longer the direction is held.
            entry.count += 1;
            entry.until = now + Math.max(45, 130 - entry.count * 8);
            run(name);
        }
    }
    held = new Map([...held].filter(([name]) => pressed.has(name)));
}

export function start(isActive) {
    active = isActive;
    const frame = () => {
        readPads();
        requestAnimationFrame(frame);
    };
    requestAnimationFrame(frame);
}

export const buttonLabel = (key, pad) => (padUsed ? pad : key);
