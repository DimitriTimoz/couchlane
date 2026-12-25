/* Moments, videos and screenshots of the games, taken in the full quality of the server. */

import { EMPTY, loadTimeline, timeOf } from '/shared/timeline.js';
import { api, picture } from './api.js';
import { close, focus, focusFirst, open } from './navigation.js';
import { nameOf, playMoment } from './state.js';
import { $, bytes, button, el, notify } from './ui.js';

const BADGES = { moment: 'Playable', video: 'Video' };

export class Moments {
    constructor() {
        this.name = 'Moments';
        this.root = el('section', { class: 'moments' });
        this.grid = el('div', { class: 'moments-grid', 'data-page': true });
        this.root.append(this.grid);
        this.items = [];
        this.observer = new IntersectionObserver((entries) => {
            for (const { target, isIntersecting } of entries) {
                if (!isIntersecting) continue;
                this.observer.unobserve(target);
                picture(target.item.picture).then((url) => { target.querySelector('img').src = url; }).catch(() => {});
            }
        }, { rootMargin: '300px' });
        this.layer = { name: 'viewer', root: $('viewer'), back: () => this.closeViewer(), command: (name) => this.viewerCommand(name) };
    }

    draw() {}

    async open() {
        let days = [];
        try {
            days = await loadTimeline(api, nameOf);
        } catch (error) {
            notify(error.message);
        }
        this.items = days.flatMap((day) => day.items);
        this.observer.disconnect();
        if (!this.items.length) {
            this.grid.replaceChildren(el('div', { class: 'empty', tabindex: 0 }, el('h2', { text: 'Nothing kept yet' }), el('p', { text: EMPTY })));
        } else {
            this.grid.replaceChildren(...days.flatMap(({ title, items }) => [el('h2', { text: title }), ...items.map((item) => this.tile(item))]));
        }
        if (!this.root.hidden) focusFirst(this.root);
    }

    tile(item) {
        const node = el('button', { type: 'button', class: `kept ${item.kind}`, onclick: () => this.view(this.items.indexOf(item)) },
            el('span', { class: 'kept-picture' }, el('img', { alt: '' }), BADGES[item.kind] && el('i', { text: item.tried ? 'Played by a friend' : BADGES[item.kind] })),
            el('span', { class: 'kept-text' }, el('b', { text: item.title }), el('i', { text: timeOf(item.when) })));
        node.item = item;
        if (item.picture) this.observer.observe(node);
        return node;
    }

    leave() {}
    selected() { return null; }

    async view(index) {
        this.index = index;
        const item = this.items[index];
        this.layer.root.querySelector('video')?.pause();
        let theirs = !item.video;
        const image = item.video || item.tried ? el('video', { loop: true }) : el('img', { alt: item.title });
        const go = item.kind === 'moment' && button('Play from here', () => { this.closeViewer(); playMoment(item); }, { class: 'k-btn primary', 'data-first': true });
        if (go) go.disabled = !item.installed;
        const pause = (item.video || item.tried) && button('Pause the video', () => (image.paused ? image.play() : image.pause()), { 'data-first': !go });
        const swap = button('See their try', async () => {
            theirs = !theirs;
            swap.textContent = theirs ? 'See your video' : 'See their try';
            try {
                image.src = (await api('POST', item.ticket[0], { ...item.ticket[1], try: theirs })).url;
                await image.play();
            } catch (error) { if (error.code) notify(error.message); }
        });
        if (pause) {
            image.onplay = () => { pause.textContent = 'Pause the video'; };
            image.onpause = () => { pause.textContent = 'Play the video'; };
            image.onerror = () => { if (image.src) notify('This video cannot be played'); };
        }
        this.layer.root.replaceChildren(image, el('div', { class: 'viewer-bar' },
            el('div', {}, el('b', { text: item.title }), el('span', {
                text: go && !item.installed ? 'Its game is not installed anymore'
                    : [new Date(item.when * 1000).toLocaleString([], { dateStyle: 'long', timeStyle: 'short' }), item.size && bytes(item.size)].filter(Boolean).join(', '),
            })),
            go, item.tried && item.video && swap, pause, button('Delete', () => this.remove(), { class: 'k-btn danger' }), button('Back', () => this.closeViewer(), { 'data-first': !item.video && !go })));
        if (this.layer.root.hidden) {
            this.layer.root.hidden = false;
            open(this.layer);
        }
        focusFirst(this.layer.root);
        if (item.video || item.tried) {
            if (item.picture) picture(item.picture).then((url) => { image.poster = url; }).catch(() => {});
            try {
                image.src = (await api('POST', item.ticket[0], { ...item.ticket[1], ...(theirs && { try: true }) })).url;
                await image.play();
            } catch (error) {
                if (error.code) notify(error.message);
            }
        } else if (item.picture) image.src = await picture(item.picture).catch(() => '');
    }

    viewerCommand(name) {
        const step = { previous: -1, next: 1, jumpBack: -1, jump: 1 }[name];
        if (name === 'close') this.remove();
        else if (step && this.items[this.index + step]) this.view(this.index + step);
        else return Boolean(step);
        return true;
    }

    closeViewer() {
        this.layer.root.hidden = true;
        // Also ends its sound and its download.
        this.layer.root.replaceChildren();
        close(this.layer);
        focus(this.grid.querySelectorAll('.kept')[this.index], true);
    }

    async remove() {
        const item = this.items[this.index];
        if (!await window.couchlaneAsk({ title: `Delete this ${item.label}?`, text: 'It will be deleted for good.', action: 'Delete', danger: true })) return;
        try {
            await api('POST', ...item.remove);
            this.closeViewer();
            await this.open();
        } catch (error) {
            notify(error.message);
        }
    }
}
