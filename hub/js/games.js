/* Every game, with the shared library component. */

import { GameLibrary } from '/shared/library.js';
import { picture } from './api.js';
import { focusFirst, usesPad } from './navigation.js';
import { play, running, state } from './state.js';
import { el } from './ui.js';

export class Games {
    constructor({ show, showOptions, addGame }) {
        this.name = 'Games';
        this.root = el('section', { class: 'games' });
        this.title = el('div', { class: 'games-focus' }, el('h1'), el('p', { class: 'meta' }));
        const box = el('div', { class: 'games-library' });
        this.root.append(this.title, box);
        this.library = new GameLibrary(box, {
            picture, onPlay: play, onOptions: showOptions, onFocus: show, onAdd: addGame,
            openSearch: (value) => window.couchlaneType({ title: 'Search games', action: 'Search', value }),
        });
        // With a controller the field opens the on-screen keyboard. A real keyboard types in it.
        this.library.search.addEventListener('click', () => { if (usesPad()) this.library.find(); });
    }

    draw() { this.library.update(state.games, running()); }

    open() {
        this.draw();
        if (this.library.shown.length) this.library.show(Math.max(0, this.library.shown.findIndex((g) => g.id === this.last)));
        else focusFirst(this.root);
    }

    leave() { this.last = this.selected()?.id; }

    selected() { return this.library.gameOf(document.activeElement); }

    command(name) {
        if (name === 'jump') this.library.jump(1);
        else if (name === 'jumpBack') this.library.jump(-1);
        else if (name === 'search') this.search();
        else if (name === 'back' && this.library.query) { this.library.setQuery(''); this.library.focusFirst(); }
        else return false;
        return true;
    }

    search(text) {
        if (usesPad() || text === undefined) {
            if (usesPad()) this.library.find();
            else this.library.search.focus();
            return;
        }
        // Typing anywhere starts a search.
        this.library.setQuery(text);
        this.library.search.focus();
    }
}
