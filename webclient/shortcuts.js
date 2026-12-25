/* Keys of this page while a game is shown. The user chooses them, and the game never sees them. */

import { $, button, el, toast } from './page.js';
import { save, settings } from './settings.js';

const ACTIONS = {
    menu: 'Menu', moment: 'Save this moment', shot: 'Screenshot', record: 'Record a video', microphone: 'Microphone', mute: 'Mute', stats: 'Statistics',
};
const MODIFIERS = [['ctrlKey', 'Ctrl'], ['altKey', 'Alt'], ['shiftKey', 'Shift'], ['metaKey', 'Meta']];
const ALONE = /^F\d+$/;

/** The place of the key on the keyboard, which does not change with Shift or Alt. */
const keysOf = (event) => [...MODIFIERS.filter(([name]) => event[name]).map(([, text]) => text), event.code].join('+');
const isModifier = (event) => /^(Control|Alt|Shift|Meta|OS|CapsLock|Fn)/.test(event.code) || !event.code;

/** What is written on the key: the same place is another letter on other keyboards. */
function labelOf(event) {
    const written = /^[a-z0-9]$/i.test(event.key) ? event.key.toUpperCase() : event.code.replace(/^(Key|Digit)/, '');
    return [...MODIFIERS.filter(([name]) => event[name]).map(([, text]) => text), written].join('+');
}

/** The action of these keys, or undefined. */
export function shortcutOf(event) {
    const keys = keysOf(event);
    return Object.keys(ACTIONS).find((action) => settings.shortcuts[action]?.keys === keys);
}

export const labelFor = (action) => settings.shortcuts[action]?.label;

/** The list in the settings of this device. */
export function shortcutList(box) {
    let stop = null;

    function listen(action, node) {
        stop?.();
        node.textContent = 'Press the keys';
        node.setAttribute('aria-pressed', 'true');
        const heard = (event) => {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (isModifier(event)) return;
            const bare = !MODIFIERS.some(([name]) => event[name]);
            if (event.code === 'Escape' && bare) stop();
            else if (['Backspace', 'Delete'].includes(event.code) && bare) choose(action, null);
            else if (!ALONE.test(event.code) && !event.ctrlKey && !event.altKey && !event.metaKey) {
                toast('The game needs this key. Use a function key, or add Ctrl or Alt.');
            } else choose(action, { keys: keysOf(event), label: labelOf(event) });
        };
        const left = () => stop?.();
        window.addEventListener('keydown', heard, true);
        node.addEventListener('blur', left);
        stop = () => {
            stop = null;
            window.removeEventListener('keydown', heard, true);
            node.removeEventListener('blur', left);
            draw(action);
        };
    }

    function choose(action, shortcut) {
        const used = shortcut && Object.keys(ACTIONS).find((other) => other !== action && settings.shortcuts[other]?.keys === shortcut.keys);
        if (used) {
            toast(`${shortcut.label} is already used: ${ACTIONS[used]}.`);
            return;
        }
        // Without a key for the menu, a keyboard could not leave the game.
        settings.shortcuts[action] = shortcut || (action === 'menu' ? { keys: 'F10', label: 'F10' } : null);
        save();
        stop();
    }

    function draw(focused) {
        box.replaceChildren(...Object.entries(ACTIONS).map(([action, text]) => {
            const node = button(labelFor(action) || 'None', () => listen(action, node));
            node.dataset.action = action;
            node.setAttribute('aria-label', `${text}: ${labelFor(action) || 'none'}`);
            return el('div', { class: 'shortcut' }, el('span', { text }), node);
        }));
        $('menuKey').textContent = labelFor('menu');
        if (focused) box.querySelector(`[data-action="${focused}"]`).focus();
    }
    draw();
}
