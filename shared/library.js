/*
 * The game library, used by the console hub and by the web client. It is made for large
 * collections: one element per game that is kept while filters change, pictures that load
 * only near the screen, and shortcuts to reach any game in a few presses.
 *
 * The page provides: picture(path) -> Promise of an address, onPlay(game), onOptions(game),
 * onFocus(game), and optionally onAdd() to add a game, and openSearch(value) -> Promise of a text, for controllers.
 */

import { storeLogo } from './store-logos.js';

const STORES = {
    steam: 'Steam', epic: 'Epic Games', gog: 'GOG', amazon: 'Amazon', own: 'Added by you', sideload: 'Added in Heroic',
    switch: 'Nintendo Switch', nes: 'NES', snes: 'Super Nintendo', n64: 'Nintendo 64', gb: 'Game Boy', gba: 'Game Boy Advance',
    nds: 'Nintendo DS', gamecube: 'GameCube and Wii', megadrive: 'Mega Drive', mastersystem: 'Master System', dreamcast: 'Dreamcast',
    pcengine: 'PC Engine', ps1: 'PlayStation', ps2: 'PlayStation 2', psp: 'PSP', arcade: 'Arcade',
};
const COLLATOR = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

const SORTS = {
    name: ['A to Z', () => 0],
    recent: ['Recently played', (a, b) => b.last_played - a.last_played],
    time: ['Most played', (a, b) => b.seconds - a.seconds],
    size: ['Largest first', (a, b) => b.size - a.size],
};
const SIZES = { large: 'Large', medium: 'Medium', small: 'Small' };

const plain = (text) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
/** The letter a name is filed under. Articles do not count, as on a shelf. */
const sortName = (name) => name.replace(/^(the|a|an|le|la|les)\s+(?=\S)/i, '');
const letterOf = (name) => {
    const first = plain(sortName(name)).match(/[a-z0-9]/)?.[0] || '#';
    return /[a-z]/.test(first) ? first.toUpperCase() : '#';
};

export const storeName = (store) => STORES[store] || store;

/** The same game is not written the same way everywhere. */
export const sameName = (a, b) => plain(a).replace(/[^\p{L}\p{N}]/gu, '') === plain(b).replace(/[^\p{L}\p{N}]/gu, '');

/** The collections made by the user. */
export const collectionNames = (games) => [...new Set(games.flatMap((game) => game.collections || []))].sort(COLLATOR.compare);

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function hue(text) {
    let value = 0;
    for (const c of text) value = (value * 31 + c.codePointAt(0)) % 360;
    return value;
}

/** Loads the pictures of tiles that come close to the screen. */
export function lazyPictures(picture) {
    const observer = new IntersectionObserver((entries) => {
        for (const { target, isIntersecting } of entries) {
            if (!isIntersecting) continue;
            observer.unobserve(target);
            picture(target.dataset.art).then(async (url) => {
                const image = new Image();
                image.alt = '';
                image.src = url;
                await image.decode();
                target.prepend(image);
                target.classList.add('pictured');
            }).catch(() => {});
        }
    }, { rootMargin: '500px' });
    return (node, path) => {
        node.dataset.art = path;
        observer.observe(node);
    };
}

/** The choices of a frame limit, in frames per second. */
export const FRAME_LIMITS = [[0, 'None'], ...[30, 40, 45, 60, 90, 120].map((fps) => [fps, String(fps)])];
export const artwork = (id, kind) => `/api/library/art?id=${encodeURIComponent(id)}&kind=${kind}`;

/** One game: its cover, or its name when there is none. */
export function gameTile(game, load) {
    const tile = el('button', 'game');
    tile.type = 'button';
    tile.dataset.id = game.id;
    tile.style.setProperty('--hue', hue(game.name));
    const cover = el('span', 'game-cover');
    cover.append(el('span', 'game-title', game.name));
    if (game.cover) load(cover, artwork(game.id, 'cover'));
    const bar = el('span', 'game-progress');
    bar.append(el('i'));
    tile.append(cover, el('span', 'game-badge'), bar);
    updateTile(tile, game, false);
    return tile;
}

export function updateTile(tile, game, running) {
    const installing = game.progress !== null && game.progress !== undefined;
    const badge = running ? 'Running' : installing ? `Installing ${Math.round(game.progress)}%` : game.setup ? 'Ready to install' : !game.installed ? 'Not installed' : '';
    tile.querySelector('.game-badge').textContent = badge;
    tile.querySelector('.game-progress').hidden = !installing;
    tile.querySelector('.game-progress i').style.transform = `scaleX(${installing ? game.progress / 100 : 0})`;
    tile.classList.toggle('missing', !game.installed);
    tile.classList.toggle('favorite', Boolean(game.favorite));
    tile.setAttribute('aria-label', [game.name, badge, game.favorite && 'favorite'].filter(Boolean).join(', '));
}

export class GameLibrary {
    constructor(root, options) {
        Object.assign(this, { root, options, games: [], shown: [], tiles: new Map(), running: null, query: '' });
        const saved = this.read();
        this.collection = 'all';
        this.sort = SORTS[saved.sort] ? saved.sort : 'name';
        this.size = SIZES[saved.size] ? saved.size : 'medium';
        this.load = lazyPictures(options.picture);
        this.build();
    }

    read() {
        try {
            return JSON.parse(localStorage.getItem('kyber-library')) || {};
        } catch {
            return {};
        }
    }

    save() {
        try {
            localStorage.setItem('kyber-library', JSON.stringify({ sort: this.sort, size: this.size }));
        } catch { /* The choice only lasts until the page closes. */ }
    }

    build() {
        this.root.classList.add('library');
        this.rail = el('nav', 'library-rail');
        this.rail.setAttribute('aria-label', 'Collections');
        const main = el('div', 'library-main');
        const bar = el('div', 'library-bar');
        this.search = el('input', 'k-input library-search');
        this.search.type = 'search';
        this.search.placeholder = 'Search';
        this.search.setAttribute('aria-label', 'Search games');
        this.search.addEventListener('input', () => { this.query = this.search.value; this.draw(); });
        this.count = el('span', 'library-count');
        this.count.setAttribute('role', 'status');
        this.sortButton = this.cycle('Sort', () => SORTS[this.sort][0], (step) => { this.sort = this.after(SORTS, this.sort, step); });
        this.sizeButton = this.cycle('Covers', () => SIZES[this.size], (step) => { this.size = this.after(SIZES, this.size, step); });
        bar.append(this.search, this.sortButton, this.sizeButton, this.count);
        if (this.options.onAdd) {
            const add = el('button', 'k-btn library-add', 'Add a game');
            add.type = 'button';
            add.addEventListener('click', () => this.options.onAdd());
            this.sizeButton.after(add);
        }
        this.grid = el('div', 'library-grid');
        this.grid.dataset.page = '';
        this.letters = el('div', 'library-letters');
        this.letters.dataset.skip = '';
        this.big = el('div', 'library-letter');
        this.big.setAttribute('aria-hidden', 'true');
        const body = el('div', 'library-body');
        body.append(this.grid, this.letters, this.big);
        main.append(bar, body);
        this.root.append(this.rail, main);
        this.grid.addEventListener('click', (event) => {
            const game = this.gameOf(event.target);
            if (game) this.options.onPlay(game);
        });
        this.grid.addEventListener('contextmenu', (event) => {
            const game = this.gameOf(event.target);
            if (!game) return;
            event.preventDefault();
            this.options.onOptions(game);
        });
        this.grid.addEventListener('focusin', (event) => {
            const game = this.gameOf(event.target);
            if (game) this.options.onFocus?.(game);
        });
    }

    after(choices, current, step) {
        const keys = Object.keys(choices);
        return keys[(keys.indexOf(current) + step + keys.length) % keys.length];
    }

    cycle(label, value, change) {
        const node = el('button', 'k-btn library-choice');
        node.type = 'button';
        const text = el('b', '', value());
        node.append(`${label}: `, text);
        node.addEventListener('click', () => {
            change(1);
            text.textContent = value();
            this.save();
            this.draw();
        });
        return node;
    }

    gameOf(node) {
        const id = node.closest?.('.game')?.dataset.id;
        return this.games.find((game) => game.id === id);
    }

    collections() {
        const visible = this.games.filter((g) => !g.hidden);
        const by = (test) => visible.filter(test);
        const rows = [
            ['all', 'All games', visible],
            ['favorites', 'Favorites', by((g) => g.favorite)],
            ...collectionNames(this.games).map((name) => [`own:${name}`, name, by((g) => g.collections?.includes(name))]),
            ['played', 'Played', by((g) => g.last_played)],
            ['new', 'Not played yet', by((g) => !g.last_played && g.installed)],
            ['installing', 'Installing', by((g) => g.progress !== null && g.progress !== undefined)],
        ];
        const stores = [...new Set(visible.map((g) => g.store))].sort((a, b) => COLLATOR.compare(storeName(a), storeName(b)));
        // One store alone is the same list as all games.
        if (stores.length > 1) for (const store of stores) rows.push([`store:${store}`, storeName(store), by((g) => g.store === store)]);
        rows.push(['hidden', 'Hidden', this.games.filter((g) => g.hidden)]);
        if (!rows.some(([id]) => id === this.collection)) this.collection = 'all';
        return rows.filter(([id, , games]) => id === 'all' || id === this.collection || games.length);
    }

    /** New data from the server. The focus and the position stay. */
    update(games, running) {
        this.games = games.map((game) => ({ ...game, progress: game.progress ?? null }))
            .sort((a, b) => COLLATOR.compare(sortName(a.name), sortName(b.name)));
        this.running = running;
        const ids = new Set(games.map((game) => game.id));
        for (const [id, entry] of this.tiles) if (!ids.has(id)) { entry.node.remove(); this.tiles.delete(id); }
        for (const game of this.games) {
            const entry = this.tiles.get(game.id);
            if (entry && entry.name === game.name && entry.cover === game.cover) updateTile(entry.node, game, game.id === running);
            else {
                const node = gameTile(game, this.load);
                updateTile(node, game, game.id === running);
                entry?.node.replaceWith(node);
                this.tiles.set(game.id, { node, name: game.name, cover: game.cover });
            }
        }
        this.draw(true);
    }

    draw(keep = false) {
        const collections = this.collections();
        const signature = JSON.stringify(collections.map(([id, , games]) => [id, games.length]).concat(this.collection));
        if (signature !== this.railSignature) {
            this.railSignature = signature;
            const focused = this.rail.contains(document.activeElement) && document.activeElement.dataset.collection;
            this.rail.replaceChildren(...collections.map(([id, name, games]) => {
                const node = el('button', 'library-collection');
                node.type = 'button';
                node.dataset.collection = id;
                node.setAttribute('aria-current', String(id === this.collection));
                if (id.startsWith('store:')) node.append(storeLogo(id.slice(6)));
                node.append(el('span', '', name), el('span', 'library-number', String(games.length)));
                node.addEventListener('click', () => this.choose(id));
                return node;
            }));
            if (focused) this.rail.querySelector(`[data-collection="${CSS.escape(focused)}"]`)?.focus();
        }
        const words = plain(this.query).split(/\s+/).filter(Boolean);
        const all = collections.find(([id]) => id === this.collection)[2];
        this.shown = all.filter((game) => {
            const name = plain(game.name);
            return words.every((word) => name.includes(word));
        }).sort(SORTS[this.sort][1]);
        this.grid.dataset.size = this.size;
        const nodes = this.shown.map((game) => this.tiles.get(game.id).node);
        const same = nodes.length && nodes.length === this.grid.children.length && nodes.every((node, i) => node === this.grid.children[i]);
        if (!same) {
            const focused = this.grid.contains(document.activeElement) ? document.activeElement : null;
            if (nodes.length) this.grid.replaceChildren(...nodes);
            else this.grid.replaceChildren(el('p', 'library-empty', this.emptyText()));
            if (focused?.isConnected) focused.focus({ preventScroll: true });
            else if (focused) nodes[0]?.focus({ preventScroll: true });
            if (!keep) this.grid.scrollTop = 0;
        }
        this.count.textContent = `${this.shown.length} ${this.shown.length === 1 ? 'game' : 'games'}`;
        this.drawLetters();
    }

    emptyText() {
        if (this.query) return `No game matches "${this.query}".`;
        if (this.collection === 'favorites') return 'Games you mark as favorite are listed here.';
        if (this.games.length) return 'There is no game in this collection.';
        return 'No game is installed yet. Install games from Steam or Heroic, or add your own, and they appear here.';
    }

    drawLetters() {
        const letters = this.sort === 'name' && this.shown.length > 30 ? [...new Set(this.shown.map((g) => letterOf(g.name)))] : [];
        if (letters.join('') === this.letterText) return;
        this.letterText = letters.join('');
        this.letters.replaceChildren(...letters.map((letter) => {
            const node = el('button', '', letter);
            node.type = 'button';
            node.tabIndex = -1;
            node.addEventListener('click', () => this.show(this.shown.findIndex((g) => letterOf(g.name) === letter), letter));
            return node;
        }));
    }

    choose(id) {
        this.collection = id;
        this.draw();
    }

    /** Move the focus to a game, with a large letter to read while going fast. */
    show(index, letter) {
        const node = this.tiles.get(this.shown[index]?.id)?.node;
        if (!node) return;
        node.focus({ preventScroll: true });
        node.scrollIntoView({ block: 'center', behavior: 'instant' });
        if (!letter) return;
        this.big.textContent = letter;
        this.big.classList.add('on');
        clearTimeout(this.bigTimer);
        this.bigTimer = setTimeout(() => this.big.classList.remove('on'), 700);
    }

    /** The next or previous letter, or a screen of games when they are not sorted by name. */
    jump(step) {
        if (!this.shown.length) return;
        const at = Math.max(0, this.shown.findIndex((g) => g.id === document.activeElement?.dataset.id));
        if (this.sort !== 'name') {
            this.show(Math.max(0, Math.min(this.shown.length - 1, at + step * 24)));
            return;
        }
        const letters = this.shown.map((g) => letterOf(g.name));
        let next = at;
        if (step > 0) while (next < letters.length - 1 && letters[next] === letters[at]) next += 1;
        else {
            // First the start of this letter, then the letter before.
            const first = letters.indexOf(letters[at]);
            next = at > first ? first : letters.indexOf(letters[Math.max(0, first - 1)]);
        }
        this.show(next, letters[next]);
    }

    setQuery(text) {
        this.query = this.search.value = text;
        this.draw();
    }

    async find() {
        if (!this.options.openSearch) {
            this.search.focus();
            this.search.select();
            return;
        }
        const text = await this.options.openSearch(this.query);
        if (text === null) return;
        if (text) this.collection = 'all';
        this.setQuery(text);
        this.focusFirst();
    }

    focusFirst() {
        this.show(0);
    }

    random() {
        const ready = this.shown.filter((g) => g.installed);
        return ready[Math.floor(Math.random() * ready.length)];
    }
}
