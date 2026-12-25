/* The login and the control API of the server. */

const handed = new URLSearchParams(location.hash.slice(1));
/** Invited by a link: "#guest=token". It stays in the address, so that the page can be loaded again. */
export const guest = handed.has('guest');
if (location.hash && !guest) history.replaceState(null, '', location.pathname);
/** Opened by the desktop client as a bare player: "#player=1&token=..." */
export const playerOnly = handed.get('player') === '1';
export { handed };

function load(key) {
    try { return JSON.parse(localStorage.getItem(key) || sessionStorage.getItem(key)); } catch { return null; }
}

// Versions up to 1.0.5 kept the password itself.
for (const key of ['kyber_auth_user', 'kyber_auth_pass', 'kyber_web_settings', 'kyber_controller_layout', 'kyber_stream_volume']) {
    localStorage.removeItem(key);
}

export let login = guest || playerOnly ? { token: handed.get(guest ? 'guest' : 'token') || '', user: '' } : load('kyber-login');

export function remember(value, keep) {
    login = value;
    localStorage.removeItem('kyber-login');
    sessionStorage.removeItem('kyber-login');
    if (value) (keep ? localStorage : sessionStorage).setItem('kyber-login', JSON.stringify(value));
}

// Behind a proxy everything shares one address. Otherwise the control API is on its own port.
export const apiBase = location.port && !['80', '443'].includes(location.port)
    ? `${location.protocol}//${location.hostname}:${handed.get('control') || 8081}` : location.origin;

let expired = () => {};
export const whenExpired = (callback) => { expired = callback; };

class ApiError extends Error {
    constructor(message, code) {
        super(message);
        this.code = code;
        // The login screen already says it.
        this.handled = code === 401;
        this.refused = code > 0 && code < 500 && code !== 429;
    }
}

export async function request(method, path, { body, raw, signal } = {}) {
    const headers = {};
    if (login?.token) headers.Authorization = `Bearer ${login.token}`;
    if (body) headers['Content-Type'] = 'application/json';
    let response;
    try {
        response = await fetch(apiBase + path, {
            method, headers, signal, cache: 'no-store', body: raw || (body && JSON.stringify(body)),
        });
    } catch (error) {
        if (signal?.aborted) throw error;
        throw new ApiError('The control service of the server cannot be reached.', 0);
    }
    const answer = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== '/api/auth/login') expired('Your session has expired. Log in again.');
    if (!response.ok) throw new ApiError(answer.error || `The server answered ${response.status}`, response.status);
    return answer;
}

/** The address of this page for a friend. */
export const guestLink = (token) => `${location.origin}${location.pathname}#guest=${token}`;

export const api = (method, path, body) => request(method, path, { body });

/** An address that works without the login, for one file and a few minutes. */
export const address = async (ticketPath, body) => apiBase + (await api('POST', ticketPath, body)).url;

/** Save a file of the server on this device. */
export async function download(ticketPath, body, name) {
    const link = document.createElement('a');
    link.href = await address(ticketPath, body);
    link.download = name;
    link.click();
}

// --- Pictures ----------------------------------------------------------------------

const pictures = new Map();

/** Address of a picture that needs the login. */
export function picture(path) {
    if (!pictures.has(path)) {
        const loading = fetch(apiBase + path, { headers: { Authorization: `Bearer ${login?.token}` } }).then(async (response) => {
            if (!response.ok) throw new Error('No picture');
            return URL.createObjectURL(await response.blob());
        });
        loading.catch(() => pictures.delete(path));
        pictures.set(path, loading);
    }
    return pictures.get(path);
}
