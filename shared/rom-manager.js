/*
 * ROM library, used by the console hub, the web client and the desktop client.
 * The page provides the transport:
 *   api(method, path, body)          returns the JSON answer, or throws an Error with a message
 *   sendChunk(query, blob, signal)   sends one piece of a file
 *   download(path, name)             saves a file. Optional
 *   uploads                          false hides everything about uploads
 */
(function () {
    'use strict';

    const SHORTCUTS = [
        ['Switch games', 'eglantine/games'], ['Updates', 'eglantine/updates'], ['DLC', 'eglantine/dlc'],
        ['Keys', 'eglantine/keys'], ['Firmware', 'eglantine/firmware'], ['All folders', ''],
    ];
    const CHUNK = 16 * 1024 * 1024;
    const PARALLEL = 3;
    const ATTEMPTS = 5;

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function button(label, onClick, className = 'k-btn') {
        const node = el('button', className, label);
        node.type = 'button';
        node.addEventListener('click', onClick);
        return node;
    }

    function size(bytes) {
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        let i = 0;
        while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i += 1; }
        return `${bytes.toFixed(i ? 1 : 0)} ${units[i]}`;
    }

    function duration(seconds) {
        if (!Number.isFinite(seconds)) return '';
        if (seconds < 60) return `${Math.ceil(seconds)} s left`;
        if (seconds < 3600) return `${Math.ceil(seconds / 60)} min left`;
        return `${Math.floor(seconds / 3600)} h ${Math.ceil((seconds % 3600) / 60)} min left`;
    }

    window.RomManager = class {
        constructor(root, transport) {
            this.transport = transport;
            this.path = SHORTCUTS[0][1];
            this.listing = null;
            this.request = 0;
            this.upload = null;
            this.build(root);
        }

        build(root) {
            root.replaceChildren();
            root.classList.add('roms');
            this.shortcuts = el('div', 'roms-shortcuts');
            for (const [name, path] of SHORTCUTS) {
                const node = button(name, () => this.open(path), '');
                node.dataset.path = path;
                this.shortcuts.append(node);
            }
            const toolbar = el('div', 'roms-toolbar');
            this.crumbs = el('div', 'roms-path');
            this.filter = el('input', 'k-input');
            this.filter.type = 'search';
            this.filter.placeholder = 'Filter';
            this.filter.setAttribute('aria-label', 'Filter files');
            this.filter.addEventListener('input', () => this.renderList());
            toolbar.append(this.crumbs, this.filter, button('New folder', () => this.createFolder()));

            this.uploadBox = el('div', 'roms-upload');
            this.uploadBox.hidden = true;
            const line = el('div', 'roms-upload-line');
            this.uploadText = el('span');
            line.append(this.uploadText, button('Cancel', () => this.upload?.abort()));
            this.uploadBar = el('progress');
            this.uploadBox.append(line, this.uploadBar);

            this.list = el('div', 'roms-list');
            const status = el('div', 'roms-status');
            this.message = el('span');
            this.message.setAttribute('role', 'status');
            this.free = el('span');
            status.append(this.message, this.free);
            root.append(this.shortcuts, toolbar, this.uploadBox, this.list, status);

            if (this.transport.uploads === false) return;
            const picker = el('input');
            picker.type = 'file';
            picker.multiple = true;
            picker.hidden = true;
            picker.addEventListener('change', () => {
                const files = [...picker.files];
                picker.value = '';
                this.send(files);
            });
            toolbar.append(button('Upload', () => picker.click(), 'k-btn primary'), picker);
            this.list.addEventListener('dragover', (event) => {
                event.preventDefault();
                this.list.classList.add('dropping');
            });
            this.list.addEventListener('dragleave', () => this.list.classList.remove('dropping'));
            this.list.addEventListener('drop', (event) => {
                event.preventDefault();
                this.list.classList.remove('dropping');
                const files = [...event.dataTransfer.items]
                    .filter((item) => item.kind === 'file' && !item.webkitGetAsEntry?.()?.isDirectory)
                    .map((item) => item.getAsFile()).filter(Boolean);
                if (files.length) this.send(files);
                else this.say('Folders cannot be uploaded. Upload an archive, then extract it.', true);
            });
        }

        say(text, isError = false) {
            this.message.textContent = text;
            this.message.classList.toggle('k-error', isError);
        }

        async open(path = this.path) {
            const request = ++this.request;
            try {
                const listing = await this.transport.api('GET', `/api/roms/browse?path=${encodeURIComponent(path)}`);
                // A slow answer must not replace the folder opened since.
                if (request !== this.request) return;
                if (path !== this.path) this.filter.value = '';
                this.path = path;
                this.listing = listing;
                this.render();
            } catch (error) {
                if (request !== this.request) return;
                if (!this.listing) this.list.replaceChildren(el('div', 'roms-message', 'The library could not be read.'));
                this.say(error.message, true);
            }
        }

        render() {
            for (const node of this.shortcuts.children) {
                node.setAttribute('aria-current', String(node.dataset.path === this.path));
            }
            this.crumbs.replaceChildren();
            this.listing.breadcrumbs.forEach((crumb, i) => {
                if (i) this.crumbs.append(el('span', '', '/'));
                this.crumbs.append(button(crumb.name, () => this.open(crumb.path), ''));
            });
            this.free.textContent = `${this.listing.free_formatted} free`;
            this.renderList();
        }

        renderList() {
            if (!this.listing) return;
            const wanted = this.filter.value.trim().toLowerCase();
            const match = (item) => item.name.toLowerCase().includes(wanted);
            const rows = [
                ...this.listing.folders.filter(match).map((item) => this.row(item, true)),
                ...this.listing.files.filter(match).map((item) => this.row(item, false)),
            ];
            const empty = wanted ? 'No file matches this filter.'
                : this.transport.uploads === false
                    ? 'This folder is empty. Add files from the web client or the desktop client.'
                    : 'This folder is empty. Drop files here to upload them.';
            this.list.replaceChildren(...(rows.length ? rows : [el('div', 'roms-message', empty)]));
        }

        row(item, isFolder) {
            const row = el('div', 'roms-row');
            const name = isFolder ? button(item.name, () => this.open(item.path), 'roms-name')
                : el('span', 'roms-name', item.name);
            name.title = item.name;
            const actions = el('div', 'roms-actions');
            if (!isFolder && (item.type === 'archive' || item.extension === '.iso')) {
                actions.append(button('Extract', (event) => this.extract(item, event.currentTarget)));
            }
            if (!isFolder && this.transport.download) {
                actions.append(button('Download', () => this.run(() => this.transport.download(item.path, item.name))));
            }
            actions.append(button('Delete', () => this.remove(item, isFolder), 'k-btn danger'));
            row.append(name,
                el('span', 'roms-detail', isFolder ? `${item.item_count} items` : item.size_formatted),
                el('span', 'roms-detail', item.modified ? new Date(item.modified * 1000).toLocaleDateString() : ''),
                actions);
            return row;
        }

        async run(task, done) {
            try {
                const result = await task();
                const text = typeof result === 'string' ? result : done;
                if (text) this.say(text);
                return true;
            } catch (error) {
                this.say(error.message, true);
                return false;
            }
        }

        async createFolder() {
            const name = await window.couchlaneAsk({ title: 'New folder', action: 'Create', input: '' });
            if (!name) return;
            const body = { path: this.path, folder_name: name };
            if (await this.run(() => this.transport.api('POST', '/api/roms/create_folder', body), `Created ${name}`)) this.open();
        }

        async remove(item, isFolder) {
            const sure = await window.couchlaneAsk({
                title: `Delete ${isFolder ? 'this folder' : 'this file'}?`,
                text: isFolder ? `${item.name} and everything inside it will be deleted for good.`
                    : `${item.name} will be deleted for good.`,
                action: 'Delete', danger: true,
            });
            if (!sure) return;
            if (await this.run(() => this.transport.api('POST', '/api/roms/delete', { path: item.path }), `Deleted ${item.name}`)) this.open();
        }

        async extract(item, node) {
            node.disabled = true;
            this.say(`Extracting ${item.name}`);
            const ok = await this.run(() => this.transport.api('POST', '/api/roms/extract', { path: item.path }), `Extracted ${item.name}`);
            node.disabled = false;
            if (ok) this.open();
        }

        async send(files) {
            if (!files.length) return;
            if (this.upload) {
                this.say('Wait for the current upload to finish.', true);
                return;
            }
            const folder = this.path;
            const control = this.upload = new AbortController();
            const total = files.reduce((sum, file) => sum + file.size, 0);
            const started = performance.now();
            const progress = { sent: 0 };
            const existing = new Set(this.listing?.files.map((f) => f.name));
            const replaced = files.filter((f) => existing.has(f.name));
            this.uploadBox.hidden = false;
            this.uploadBar.max = Math.max(1, total);
            let warning = '';
            try {
                if (replaced.length && !await window.couchlaneAsk({
                    title: 'Replace existing files?', text: replaced.map((f) => f.name).join(', '), action: 'Replace', danger: true,
                })) return;
                for (const [i, file] of files.entries()) {
                    const update = () => {
                        const speed = progress.sent / Math.max(0.5, (performance.now() - started) / 1000);
                        this.uploadBar.value = progress.sent;
                        this.uploadText.textContent = `${file.name} (${i + 1} of ${files.length}), ${size(speed)}/s, `
                            + duration((total - progress.sent) / speed);
                    };
                    update();
                    const result = await this.sendFile(file, folder, control.signal, progress, update);
                    if (result.warning) warning = `${file.name}: ${result.warning}`;
                }
                this.say(warning || `Uploaded ${files.length === 1 ? files[0].name : `${files.length} files`}`, Boolean(warning));
            } catch (error) {
                this.say(control.signal.aborted ? 'Upload cancelled' : error.message, !control.signal.aborted);
            } finally {
                this.upload = null;
                this.uploadBox.hidden = true;
                this.open();
            }
        }

        async sendFile(file, folder, signal, progress, update) {
            if (!file.size) throw new Error(`${file.name} is empty`);
            const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
            const count = Math.ceil(file.size / CHUNK);
            const stop = new AbortController();
            const abort = () => stop.abort();
            signal.addEventListener('abort', abort);
            if (signal.aborted) abort();
            let next = 0;
            let final = null;
            const worker = async () => {
                while (next < count) {
                    if (stop.signal.aborted) throw new Error('Upload cancelled');
                    const index = next++;
                    const blob = file.slice(index * CHUNK, (index + 1) * CHUNK);
                    const answer = await this.sendChunk({
                        upload_id: id, filename: file.name, target_path: folder, chunk_index: index,
                        chunk_offset: index * CHUNK, total_chunks: count, total_size: file.size,
                    }, blob, stop.signal);
                    if (answer.status === 'completed') final = answer;
                    progress.sent += blob.size;
                    update();
                }
            };
            try {
                await Promise.all(Array.from({ length: Math.min(PARALLEL, count) }, () => worker().catch((error) => {
                    abort();
                    throw error;
                })));
                if (!final) throw new Error(`${file.name} was not completed by the server`);
                return final;
            } catch (error) {
                this.transport.api('POST', '/api/roms/cancel_upload', { upload_id: id }).catch(() => {});
                throw error;
            } finally {
                signal.removeEventListener('abort', abort);
            }
        }

        async sendChunk(query, blob, signal) {
            for (let attempt = 1; ; attempt += 1) {
                try {
                    return await this.transport.sendChunk(query, blob, signal);
                } catch (error) {
                    // A refusal by the server will not change. A lost connection may come back.
                    if (signal.aborted || error.refused || attempt === ATTEMPTS) throw error;
                    await new Promise((resolve) => setTimeout(resolve, 500 * 2 ** attempt));
                }
            }
        }
    };
})();
