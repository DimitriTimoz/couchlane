/* Small helpers of the page. */

export const $ = (id) => document.getElementById(id);

export function el(tag, options = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(options)) {
        if (value === undefined || value === null || value === false) continue;
        if (name === 'text') node.textContent = value;
        else if (name === 'class') node.className = value;
        else if (name.startsWith('on')) node.addEventListener(name.slice(2), value);
        else node.setAttribute(name, value === true ? '' : value);
    }
    node.append(...children.filter(Boolean));
    return node;
}

export const button = (text, onclick, name = 'k-btn') => el('button', { type: 'button', class: name, text, onclick });

let timer;
export function toast(text) {
    $('toast').textContent = text;
    $('toast').hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => { $('toast').hidden = true; }, 6000);
}

export function screen(name) {
    for (const id of ['login', 'lobby', 'stage', 'over']) $(id).hidden = id !== name;
}

/** Run a request, and show what went wrong. Returns whether it worked. */
export async function attempt(task, done) {
    try {
        await task();
        if (done) toast(done);
        return true;
    } catch (error) {
        if (error.code !== 401) toast(error.message);
        return false;
    }
}

export function bytes(value) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let i = 0;
    while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
    return `${value.toFixed(value < 10 && i > 2 ? 1 : 0)} ${units[i]}`;
}

export function played(seconds) {
    if (seconds < 60) return '';
    return seconds < 3600 ? `${Math.round(seconds / 60)} min played` : `${Math.round(seconds / 360) / 10} h played`;
}

export const day = (time) => new Date(time * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
