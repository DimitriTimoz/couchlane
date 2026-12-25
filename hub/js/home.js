/* The first screen: what was played last, the favorites and the applications. */

import { gameTile, lazyPictures, updateTile } from '/shared/library.js';
import { picture } from './api.js';
import { focus } from './navigation.js';
import { find, isGame, isRunning, play, running, state } from './state.js';
import { el, icon } from './ui.js';

const RECENT = 16;
const load = lazyPictures(picture);
const color = (item) => (/^#[0-9a-f]{6}$/i.test(item.color || '') ? item.color : '#94a3b8');

function appTile(item) {
    const tile = el('button', { type: 'button', class: `app${item.installed ? '' : ' missing'}`, 'data-id': item.id, style: { '--color': color(item) } },
        icon(item.icon), el('span', { class: 'app-name', text: item.name }), el('span', { class: 'app-state' }));
    return tile;
}

function runningTile(item) {
    const tile = el('button', { type: 'button', class: 'now', 'data-id': item.id, 'data-first': true, style: { '--color': color(item) } });
    if (!isGame(item)) tile.append(icon(item.icon));
    tile.append(el('span', { class: 'now-text' }, el('b', { text: item.name }), el('span', { class: 'now-state' })));
    return tile;
}

export class Home {
    constructor({ show, openGames, openRoms }) {
        Object.assign(this, { show, openGames, openRoms, name: 'Home', signature: '', previewed: null });
        this.root = el('section', { class: 'home' });
        this.hero = el('div', { class: 'hero' }, el('h1', { id: 'title' }), el('p', { class: 'meta', id: 'meta' }), el('p', { class: 'desc', id: 'desc' }));
        this.rows = el('div', { class: 'rows', 'data-page': true });
        this.root.append(this.hero, this.rows);
        this.rows.addEventListener('focusin', ({ target }) => {
            const item = this.itemOf(target);
            this.last = { row: target.closest('.row')?.dataset.id, id: item?.id };
            if (item) this.show(item);
            else if (target.dataset.more) this.show({ id: '', name: 'All games', desc: 'Filter, sort and search everything that is installed.' });
        });
        this.rows.addEventListener('click', ({ target }) => {
            if (target.closest('[data-more]')) return this.openGames();
            const item = this.itemOf(target);
            if (item?.id === 'rom-manager') return this.openRoms();
            return play(item);
        });
    }

    itemOf(node) { return find(node?.closest?.('[data-id]')?.dataset.id); }

    lists() {
        const now = find(running());
        const games = state.games.filter((g) => !g.hidden);
        const played = [...games, ...state.apps].filter((i) => i.last_played && i.id !== now?.id && (i.installed || isGame(i)))
            .sort((a, b) => b.last_played - a.last_played).slice(0, RECENT);
        // A new server has games but no history yet.
        const waiting = games.filter((g) => !g.last_played).slice(0, Math.max(0, 8 - played.length));
        const recent = [...played, ...waiting];
        const rows = [];
        if (now || recent.length) rows.push({ id: 'recent', title: now || played.length ? 'Jump back in' : 'Your games', now, items: recent, more: games.length > recent.length });
        const favorites = [...games, ...state.apps].filter((i) => i.favorite);
        if (favorites.length) rows.push({ id: 'favorites', title: 'Favorites', items: favorites });
        for (const category of state.categories) {
            const found = state.apps.filter((app) => category.id !== 'all' && app.category === category.id);
            if (found.length) rows.push({ id: category.id, title: category.id === 'launchers' ? 'Stores and launchers' : category.name, items: found, apps: true });
        }
        return rows;
    }

    draw() {
        const rows = this.lists();
        const signature = JSON.stringify(rows.map((r) => [r.id, r.title, r.now?.id, r.more, r.items.map((i) => [i.id, i.cover, i.installed])]));
        if (signature !== this.signature) {
            this.signature = signature;
            const had = this.rows.contains(document.activeElement);
            this.rows.replaceChildren(...rows.map((entry) => {
                const line = el('div', { class: 'row-items', 'data-row': true });
                if (entry.now) line.append(runningTile(entry.now));
                line.append(...entry.items.map((item) => (isGame(item) && !entry.apps ? gameTile(item, load) : appTile(item))));
                if (entry.more) line.append(el('button', { type: 'button', class: 'app more', 'data-more': true }, el('span', { class: 'app-name', text: `All ${state.games.length} games` })));
                return el('div', { class: `row${entry.apps ? ' small' : ''}`, 'data-id': entry.id }, el('h2', { text: entry.title }), line);
            }));
            this.previewed = null;
            if (had) this.restore();
        }
        for (const tile of this.rows.querySelectorAll('.row-items [data-id]')) {
            const item = find(tile.dataset.id);
            if (!item) continue;
            if (tile.classList.contains('game')) updateTile(tile, item, isRunning(item));
            else if (tile.classList.contains('app')) tile.querySelector('.app-state').textContent = !item.installed ? 'Not installed' : isRunning(item) ? 'Running' : '';
            else this.drawRunning(tile);
        }
        const item = this.itemOf(document.activeElement);
        if (item) this.show(item);
    }

    drawRunning(tile) {
        const { state: status, paused, background, preview, windows } = state.session;
        tile.querySelector('.now-state').textContent = status === 'starting' ? 'Starting' : status === 'stopping' ? 'Closing'
            : paused ? 'Paused' : background ? 'In the background' : windows?.length > 1 ? `${windows.length} windows` : 'Running';
        if (!preview || preview === this.previewed) return;
        this.previewed = preview;
        picture(`/api/session/preview?at=${preview}`).then((url) => {
            tile.style.setProperty('--picture', `url("${url}")`);
            tile.classList.add('pictured');
        }).catch(() => {});
    }

    /** Focus what was selected, or the closest thing that is still there. */
    restore() {
        const { row, id } = this.last || {};
        const same = id && [...this.rows.querySelectorAll(`.row-items [data-id="${CSS.escape(id)}"]`)];
        focus((same && (same.find((node) => node.closest('.row').dataset.id === row) || same[0])) || this.rows.querySelector('.row-items > *'), true);
    }

    open() {
        this.draw();
        this.restore();
    }

    leave() {}

    selected() { return this.itemOf(document.activeElement); }
}
