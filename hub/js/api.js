/* The control API of the server, and the pictures it serves. */

const TOKEN_KEY = 'kyber-kiosk';

// The browser is started with the token in the address, which is removed at once.
const fromAddress = new URLSearchParams(location.hash.slice(1)).get('kiosk');
if (fromAddress) {
    sessionStorage.setItem(TOKEN_KEY, fromAddress);
    history.replaceState(null, '', location.pathname);
}
export const token = sessionStorage.getItem(TOKEN_KEY);
const authorization = { Authorization: `Kiosk ${token}` };

export async function api(method, path, body) {
    let response;
    try {
        response = await fetch(path, {
            method, cache: 'no-store',
            headers: { ...authorization, ...(body ? { 'Content-Type': 'application/json' } : {}) },
            body: body && JSON.stringify(body),
        });
    } catch {
        throw new Error('The server is not responding');
    }
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) {
        const error = new Error(answer.error || `The server answered ${response.status}`);
        error.refused = response.status < 500 && response.status !== 429;
        error.code = response.status;
        throw error;
    }
    return answer;
}

/* Pictures need the login too, so an address in <img> is not enough. Decoded pictures of a
 * large library use a lot of memory: the ones that were not used for longest are dropped. */
const KEPT = 160;
const pictures = new Map();

export function picture(path) {
    let entry = pictures.get(path);
    if (entry) {
        pictures.delete(path);
    } else {
        entry = fetch(path, { headers: authorization }).then(async (response) => {
            if (!response.ok) throw new Error('No picture');
            return URL.createObjectURL(await response.blob());
        });
        entry.catch(() => pictures.delete(path));
    }
    pictures.set(path, entry);
    if (pictures.size > KEPT) {
        const [oldest, dropped] = pictures.entries().next().value;
        pictures.delete(oldest);
        dropped.then((url) => URL.revokeObjectURL(url)).catch(() => {});
    }
    return entry;
}

export { artwork } from '/shared/library.js';
