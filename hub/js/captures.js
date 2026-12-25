/* Screenshots and videos, taken in the full quality of the server. */

import { api, picture } from './api.js';
import { close, focus, focusFirst, open } from './navigation.js';
import { nameOf } from './state.js';
import { $, ago, bytes, button, el, notify } from './ui.js';

const address = (capture) => `/api/captures/file?name=${encodeURIComponent(capture.name)}${capture.video ? '&poster=1' : ''}`;

export class Captures {
    constructor() {
        this.name = 'Captures';
        this.root = el('section', { class: 'captures' });
        this.grid = el('div', { class: 'captures-grid', 'data-page': true });
        this.root.append(this.grid);
        this.captures = [];
        this.observer = new IntersectionObserver((entries) => {
            for (const { target, isIntersecting } of entries) {
                if (!isIntersecting) continue;
                this.observer.unobserve(target);
                picture(address(target.capture)).then((url) => { target.querySelector('img').src = url; }).catch(() => {});
            }
        }, { rootMargin: '300px' });
        this.layer = { name: 'viewer', root: $('viewer'), back: () => this.closeViewer(), command: (name) => this.viewerCommand(name) };
    }

    draw() {}

    async open() {
        try {
            this.captures = (await api('GET', '/api/captures')).captures;
        } catch (error) {
            notify(error.message);
        }
        if (!this.captures.length) {
            this.grid.replaceChildren(el('div', { class: 'empty', tabindex: 0 },
                el('h2', { text: 'No capture yet' }),
                el('p', { text: 'Hold the Guide button while you play, then take a screenshot or record a video. You can download your captures from the web client.' })));
        } else {
            this.grid.replaceChildren(...this.captures.map((capture, i) => {
                const node = el('button', { type: 'button', class: `capture${capture.video ? ' video' : ''}`, onclick: () => this.view(i), 'aria-label': `${nameOf(capture.app)}, ${ago(capture.when)}` },
                    el('img', { alt: '' }), el('span', {}, el('b', { text: capture.app === 'screen' ? 'Home screen' : nameOf(capture.app) }), el('i', { text: ago(capture.when) })));
                node.capture = capture;
                this.observer.observe(node);
                return node;
            }));
        }
        if (!this.root.hidden) focusFirst(this.root);
    }

    leave() {}
    selected() { return null; }

    async view(index) {
        this.index = index;
        const capture = this.captures[index];
        this.layer.root.querySelector('video')?.pause();
        const image = capture.video ? el('video', { loop: true }) : el('img', { alt: `Capture of ${nameOf(capture.app)}` });
        const pause = capture.video && button('Pause', () => (image.paused ? image.play() : image.pause()), { 'data-first': true });
        if (pause) {
            image.onplay = () => { pause.textContent = 'Pause'; };
            image.onpause = () => { pause.textContent = 'Play'; };
            image.onerror = () => { if (image.src) notify('This video cannot be played'); };
        }
        this.layer.root.replaceChildren(image, el('div', { class: 'viewer-bar' },
            el('div', {}, el('b', { text: capture.app === 'screen' ? 'Home screen' : nameOf(capture.app) }),
                el('span', { text: `${new Date(capture.when * 1000).toLocaleString([], { dateStyle: 'long', timeStyle: 'short' })}, ${bytes(capture.size)}` })),
            pause, button('Delete', () => this.remove(), { class: 'k-btn danger' }), button('Back', () => this.closeViewer(), { 'data-first': !capture.video })));
        if (this.layer.root.hidden) {
            this.layer.root.hidden = false;
            open(this.layer);
        }
        focusFirst(this.layer.root);
        if (capture.video) {
            try {
                image.src = (await api('POST', '/api/captures/ticket', { name: capture.name })).url;
                await image.play();
            } catch (error) {
                if (error.code) notify(error.message);
            }
        } else image.src = await picture(address(capture)).catch(() => '');
    }

    viewerCommand(name) {
        const step = { previous: -1, next: 1, jumpBack: -1, jump: 1 }[name];
        if (name === 'close') this.remove();
        else if (step && this.captures[this.index + step]) this.view(this.index + step);
        else return Boolean(step);
        return true;
    }

    closeViewer() {
        this.layer.root.hidden = true;
        // Also ends its sound and its download.
        this.layer.root.replaceChildren();
        close(this.layer);
        focus(this.grid.children[this.index], true);
    }

    async remove() {
        const capture = this.captures[this.index];
        if (!await window.couchlaneAsk({ title: 'Delete this capture?', text: 'It will be deleted for good.', action: 'Delete', danger: true })) return;
        try {
            await api('POST', '/api/captures/delete', { name: capture.name });
            this.closeViewer();
            await this.open();
        } catch (error) {
            notify(error.message);
        }
    }
}
