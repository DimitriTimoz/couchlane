/* Preferences of the server, save backups, and what the machine is. */

import { sameName } from '/shared/library.js';
import { api, artwork, picture } from './api.js';
import { close, focus, focusFirst, open } from './navigation.js';
import { nameOf, running, state } from './state.js';
import { $, ago, button, bytes, el, notify, sounds } from './ui.js';

const IDLE = [[0, 'Keep it running'], [5, 'Close after 5 minutes'], [15, 'Close after 15 minutes'], [30, 'Close after 30 minutes'],
    [60, 'Close after 1 hour'], [120, 'Close after 2 hours'], [240, 'Close after 4 hours']];
const ON_OFF = [[false, 'Off'], [true, 'On']];

function row(title, detail, control) {
    return el('div', { class: 'setting' }, el('div', {}, el('b', { text: title }), detail && el('span', { text: detail })), control);
}

/** A value changed with left and right, or by pressing it. */
export function choice(values, value, change) {
    const node = el('button', { type: 'button', class: 'choice' });
    let at = Math.max(0, values.findIndex(([v]) => v === value));
    const draw = () => {
        node.textContent = values[at][1];
        node.classList.toggle('on', values[at][0] === true);
    };
    node.step = async (by, wrap = false) => {
        const next = wrap ? (at + by) % values.length : Math.max(0, Math.min(values.length - 1, at + by));
        if (next === at) return;
        const before = at;
        at = next;
        draw();
        try {
            await change(values[at][0]);
        } catch (error) {
            at = before;
            draw();
            notify(error.message);
        }
    };
    node.addEventListener('click', () => node.step(1, true));
    draw();
    return node;
}

export function volumeSlider(level) {
    const text = el('output', { text: `${level}%` });
    const range = el('input', { type: 'range', min: 0, max: 100, step: 5, value: level, 'aria-label': 'Volume' });
    let timer;
    range.addEventListener('input', () => {
        text.textContent = `${range.value}%`;
        state.settings.volume = Number(range.value);
        clearTimeout(timer);
        timer = setTimeout(() => api('POST', '/api/volume', { level: Number(range.value) }).catch((error) => notify(error.message)), 80);
    });
    return el('div', { class: 'range' }, range, text);
}

export class Settings {
    constructor() {
        this.name = 'Settings';
        this.root = el('section', { class: 'settings', 'data-page': true });
        this.layer = { name: 'saves', root: $('options'), back: () => this.closeSaves() };
    }

    draw() {}

    async change(values) {
        Object.assign(state.settings, await api('POST', '/api/settings', values));
        sounds.on = state.settings.sounds;
    }

    async open() {
        try {
            const [settings, system] = await Promise.all([api('GET', '/api/settings'), api('GET', '/api/system')]);
            Object.assign(state.settings, settings);
            this.system = system;
        } catch (error) {
            notify(error.message);
        }
        const set = state.settings;
        const toggle = (key) => choice(ON_OFF, Boolean(set[key]), (value) => this.change({ [key]: value }));
        this.saves = el('div', { class: 'setting-group' });
        this.root.replaceChildren(
            el('h2', { text: 'When you disconnect' }),
            row('The running game', 'Counts from the moment nobody is connected. A download in progress is never interrupted.',
                choice(IDLE, set.idle_minutes, (value) => this.change({ idle_minutes: value }))),
            row('Pause it', 'Freezes the game after 45 seconds and continues when you are back. Online games lose their connection.', toggle('pause')),
            row('Go on where you left', 'Console games open at the exact place where you closed them. Their options can start them from the beginning.', toggle('resume')),
            el('h2', { text: 'Videos' }),
            row('Keep the last minute', 'Adds the video of what led to it to every moment you save. Costs a little of the graphics card while you play.', toggle('replay')),
            el('h2', { text: 'Sound' }),
            set.volume === null || set.volume === undefined ? '' : row('Volume of the server', '', volumeSlider(set.volume)),
            row('Sounds of this menu', '', toggle('sounds')),
            el('h2', { text: 'Game saves' }), this.saves,
            el('h2', { text: 'This server' }), this.about());
        if (!this.root.hidden) focusFirst(this.root);
        this.drawSaves();
    }

    about() {
        const s = this.system || {};
        const facts = [['Name', s.hostname], ['Graphics', s.gpu], ['Video encoder', s.accelerated ? `${s.encoder}, on the graphics card` : s.encoder],
            ['Picture', s.resolution], ['Games disk', state.disk && `${bytes(state.disk.free)} free of ${bytes(state.disk.total)}`], ['Version', s.version]];
        return el('dl', { class: 'about', tabindex: 0 }, ...facts.filter(([, value]) => value)
            .flatMap(([name, value]) => [el('dt', { text: name }), el('dd', { text: value })]));
    }

    async drawSaves() {
        clearTimeout(this.timer);
        let data;
        try {
            data = await api('GET', '/api/saves');
        } catch (error) {
            this.saves.replaceChildren(row('Backups', error.message));
            return;
        }
        if (!data.available) {
            this.saves.replaceChildren(row('Backups', 'Ludusavi is not part of this image, so saves are not backed up.'));
            return;
        }
        this.list = data.saves;
        const last = data.running ? 'Looking for saves now' : data.error ? `The last backup failed: ${data.error}`
            : data.finished ? `Last backup ${ago(data.finished)}, ${data.games} games` : `${data.saves.length} games have a backup`;
        const backUp = button('Back up now', async () => {
            try {
                await api('POST', '/api/saves/backup', {});
            } catch (error) { notify(error.message); }
            this.drawSaves();
        });
        backUp.disabled = data.running;
        const had = this.saves.contains(document.activeElement);
        this.saves.replaceChildren(
            row('Back up after each game', 'Copies the saves of your games to the games disk. The last 5 versions are kept.',
                choice(ON_OFF, Boolean(state.settings.backup), (value) => this.change({ backup: value }))),
            row('Backups', last, el('div', { class: 'pair' }, backUp,
                data.saves.length ? button('Restore a save', () => this.showSaves()) : null)));
        if (had) focus(this.saves.querySelector('.pair button:not(:disabled)'), true);
        if (data.running && !this.root.hidden) this.timer = setTimeout(() => this.drawSaves(), 2000);
    }

    showSaves(game) {
        const sheet = this.layer.root.firstElementChild;
        const entry = game && this.list.find((g) => g.game === game);
        const known = game && state.games.find((g) => g.cover && sameName(g.name, game));
        const cover = known && el('div', { class: 'sheet-cover' });
        if (cover) picture(artwork(known.id, 'cover')).then((url) => cover.append(el('img', { src: url, alt: '' }))).catch(() => {});
        sheet.replaceChildren(cover || '', el('h2', { text: game || 'Restore a save' }),
            el('p', { text: entry ? 'Choose the version to go back to. The current save is backed up first.' : 'Choose a game.' }),
            el('div', { class: 'sheet-list', 'data-page': true }, ...(entry
                ? entry.backups.map((b) => button(`${new Date(b.when * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}, ${bytes(b.bytes)}`, () => this.restore(game, b)))
                : this.list.map((g) => button(g.game, () => this.showSaves(g.game))))));
        this.layer.back = () => (entry ? this.showSaves() : this.closeSaves());
        if (this.layer.root.hidden) {
            this.layer.root.hidden = false;
            open(this.layer);
        }
        focusFirst(sheet);
    }

    closeSaves() {
        this.layer.root.hidden = true;
        close(this.layer);
    }

    async restore(game, backup) {
        if (running()) {
            notify(`Close ${nameOf(running())} first: it could overwrite the save.`);
            return;
        }
        if (!await window.couchlaneAsk({ title: `Restore ${game}?`, action: 'Restore',
            text: `The save goes back to ${new Date(backup.when * 1000).toLocaleString()}. If the game uses a cloud save, its store may ask which one to keep.` })) return;
        notify('Restoring the save', 'done');
        try {
            await api('POST', '/api/saves/restore', { game, id: backup.id });
            this.closeSaves();
            notify(`The save of ${game} was restored`, 'done');
            this.drawSaves();
        } catch (error) {
            notify(error.message);
        }
    }

    leave() { clearTimeout(this.timer); }
    selected() { return null; }
}
