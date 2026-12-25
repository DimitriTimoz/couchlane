/* What the server has, what runs, and the actions every screen offers. */

import { api } from './api.js';
import { notify, sound } from './ui.js';

export const state = {
    categories: [], apps: [], games: [], activity: {}, disk: null,
    session: { state: 'idle', view: 'hub', app: null, windows: [] },
    settings: { sounds: true }, launching: null,
};

const listeners = new Set();
/** Call ``listener(what)`` after a change of 'session', 'library' or 'launch'. */
export const watch = (listener) => listeners.add(listener);
export const changed = (what) => listeners.forEach((listener) => listener(what));

export const items = () => [...state.games, ...state.apps];
export const find = (id) => items().find((item) => item.id === id);
export const nameOf = (id) => find(id)?.name || id;
export const isGame = (item) => Boolean(item?.store);
export const running = () => (state.session.app && state.session.state !== 'idle' ? state.session.app : null);
export const isRunning = (item) => Boolean(item) && running() === item.id;

/** The answer of the server about the running application. */
export function setSession(session) {
    const before = state.session;
    state.session = session;
    if (state.launching) {
        const done = session.state === 'running' && session.app === state.launching;
        if (done || (session.state === 'idle' && !session.next)) state.launching = null;
        changed('launch');
    } else if (session.state === 'starting' && before.state === 'running' && before.app === session.app) {
        // Steam has its answer, and the game has not opened its window yet.
        state.launching = session.app;
        changed('launch');
    }
    // An error from before this page was opened is old news.
    if (before.status && session.error && session.error !== before.error) {
        const app = session.error.split(' ')[0];
        notify(find(app) ? session.error.replace(app, nameOf(app)) : session.error);
    }
    if (before.status && session.video?.error && session.video.error !== before.video?.error) notify(session.video.error);
    // These change all the time, and nothing has to be drawn again for them.
    const quiet = ({ seconds, video, ...rest }) => ({ ...rest, video: video && [video.recording, video.replay > 0, video.saving] });
    const [rest, old] = [quiet(session), quiet(before)];
    if (JSON.stringify(rest) !== JSON.stringify(old)) changed('session');
    return before;
}

export async function refreshLibrary() {
    const data = await api('GET', '/api/library');
    const favorites = new Set(data.favorites);
    Object.assign(state, { games: data.games, activity: data.activity, disk: data.disk });
    for (const app of state.apps) {
        const own = data.activity[app.id] || { last: 0, seconds: 0 };
        Object.assign(app, { last_played: own.last, seconds: own.seconds, favorite: favorites.has(app.id) });
    }
    changed('library');
}

export async function send(action, values = {}) {
    try {
        setSession(await api('POST', '/api/session', { action, ...values }));
        return true;
    } catch (error) {
        notify(error.message);
        return false;
    }
}

export async function play(item, restart = false) {
    if (!item || state.launching) return;
    if (item.progress !== null && item.progress !== undefined) {
        notify(`${item.name} is still being installed: ${Math.round(item.progress)}% is done.`);
        return;
    }
    if (!item.installed) {
        notify(`${item.name} is not installed on this server.`);
        return;
    }
    if (isRunning(item) && !restart) {
        sound('accept');
        await send('resume');
        return;
    }
    const app = running();
    const related = isGame(item) && item.launcher && find(app)?.id === item.launcher;
    if (app && !related && !await window.couchlaneAsk({
        title: `Close ${nameOf(app)}?`, danger: true,
        action: restart ? 'Restart' : `Close and play`,
        text: restart ? 'Progress that is not saved will be lost.'
            : `Only one game runs at a time. Progress that is not saved in ${nameOf(app)} will be lost.`,
    })) return;
    sound('accept');
    state.launching = item.id;
    changed('launch');
    if (!await send('launch', { app: item.id, restart })) {
        state.launching = null;
        changed('launch');
    }
}

export async function stop() {
    const app = running();
    if (!app) return;
    if (await window.couchlaneAsk({
        title: `Close ${nameOf(app)}?`, text: 'Progress that is not saved will be lost.', action: 'Close', danger: true,
    })) send('stop');
}

async function change(path, values, done) {
    try {
        await api('POST', path, values);
        await refreshLibrary();
        if (done) notify(done, 'done');
    } catch (error) {
        notify(error.message);
    }
}

export const toggleFavorite = (item) => change('/api/library/favorite', { id: item.id, favorite: !item.favorite },
    item.favorite ? `${item.name} is no longer a favorite` : `${item.name} is now a favorite`);

export const toggleHidden = (item) => change('/api/library/hidden', { id: item.id, hidden: !item.hidden },
    item.hidden ? `${item.name} is back in the library` : `${item.name} is now in the Hidden collection`);

/** Change the frame limit or the measurements. It works at once in a running game. */
export const tune = (id, values) => change('/api/library/performance', { id, ...values });

export const collect = (item, name, member) => change('/api/library/collection', { id: item.id, name, member });
