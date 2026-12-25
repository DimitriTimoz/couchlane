/* Adding a game that comes from no store, in the panel at the side of the hub. */

import { createAdded } from '/shared/added.js';
import { api } from './api.js';
import { close, focusFirst, isOpen, open } from './navigation.js';
import { find, play, refreshLibrary } from './state.js';
import { $, button, notify } from './ui.js';

const panel = { name: 'added', root: $('added'), back: hide };
let shown;

function hide() {
    shown?.stop();
    panel.root.hidden = true;
    close(panel);
}

function start() {
    const sheet = panel.root.firstElementChild;
    shown?.stop();
    shown = createAdded(sheet, {
        api, button, list: 'sheet-list', close: hide, changed: () => refreshLibrary().catch(() => {}),
        toast: (text) => notify(text, 'done'),
        ask: async ({ title, action, value, empty }) => {
            const text = (await window.couchlaneType({ title, action, value }))?.trim();
            return empty ? text ?? null : text || null;
        },
        browse: () => { hide(); play(find('browser')); }, canBrowse: Boolean(find('browser')?.installed),
        focus: focusFirst,
    });
    panel.root.hidden = false;
    if (!isOpen(panel)) open(panel);
    return shown;
}

export const addGame = () => start().open();
export const manageGame = (item) => start().manage(item);

$('added').addEventListener('click', (event) => { if (event.target === $('added') && isOpen(panel)) hide(); });
