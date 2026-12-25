/* What was kept while playing: moments that go on, videos and pictures, the newest first. */

import { storeName } from './library.js';

const dayOf = (time) => new Date(time * 1000).toDateString();

function titleOf(time) {
    const day = dayOf(time);
    const now = Date.now() / 1000;
    if (day === dayOf(now)) return 'Today';
    if (day === dayOf(now - 86400)) return 'Yesterday';
    const date = new Date(time * 1000);
    const year = date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric';
    return date.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long', year });
}

/** The name of a game that may be gone. */
function gameName(app, nameOf) {
    const name = nameOf(app);
    if (name !== app) return name;
    if (app === 'screen') return 'Home screen';
    const [store] = app.split('-');
    return store === app ? app : store === 'rom' ? 'A console game' : `A game of ${storeName(store)}`;
}

function fromMoment(moment, nameOf) {
    const { id, app, clip, picture, when, shared, installed, message, tried } = moment;
    const file = (kind) => `/api/moments/file?id=${id}&kind=${kind}`;
    return {
        kind: 'moment', key: id, id, app, when, shared, installed, message, tried, video: clip,
        title: moment.name || gameName(app, nameOf), picture: picture ? file('picture') : null,
        ticket: ['/api/moments/ticket', { id }], file: file('clip'), fileName: `moment-${id}.mp4`,
        remove: ['/api/moments/delete', { id }], label: 'moment',
    };
}

function fromCapture(capture, nameOf) {
    const { name, app, video, when, size } = capture;
    const file = `/api/captures/file?name=${encodeURIComponent(name)}`;
    return {
        kind: video ? 'video' : 'picture', key: name, app, when, size, video,
        title: gameName(app, nameOf), picture: video ? `${file}&poster=1` : file,
        ticket: ['/api/captures/ticket', { name }], file, fileName: name,
        remove: ['/api/captures/delete', { name }], label: video ? 'video' : 'picture',
    };
}

/** Everything that was kept, by day: [{ title, items }]. ``nameOf(app)`` gives the name of a game. */
export async function loadTimeline(api, nameOf) {
    const [{ moments }, { captures }] = await Promise.all([api('GET', '/api/moments'), api('GET', '/api/captures')]);
    const items = [...moments.map((moment) => fromMoment(moment, nameOf)), ...captures.map((capture) => fromCapture(capture, nameOf))]
        .sort((a, b) => b.when - a.when);
    const days = [];
    for (const item of items) {
        const title = titleOf(item.when);
        if (days.at(-1)?.title !== title) days.push({ title, items: [] });
        days.at(-1).items.push(item);
    }
    return days;
}

export const timeOf = (time) => new Date(time * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

/** Whether to propose the videos: there are moments, and none could have one. */
export const lacksVideos = (days, settings) => !settings.replay && days.some((day) => day.items.some((item) => item.kind === 'moment' && !item.video));
export const PROPOSAL = 'New moments have a picture but no video. The server can also keep the minute that led to each one.';

export const EMPTY = 'Open the menu while you play a console game and choose "Save this moment": you can go on from there whenever you want, '
    + 'or send it to a friend who plays it in a browser. Screenshots and videos of every game are kept here too.';
