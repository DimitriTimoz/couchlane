/* The video stream: connection, picture, sound and statistics. No page logic here. */

import { Adaptation, START } from './adapt.js';
import init, { AudioResumeState, AuthCredentials, Client, StreamingConfigBuilder, supportedVideoCodecs } from './kyclient_wasm.js';

// Compiled once, for this page and for the worker below.
const code = WebAssembly.compileStreaming(fetch(new URL('kyclient_wasm_bg.wasm', import.meta.url)));
const ready = init({ module_or_path: code });

/*
 * Kyber draws in a worker, which downloads the whole module again when the video starts. On a
 * slow connection the picture then stays black for seconds, while the video takes all the room.
 * So the next worker is always ready, with the module that this page has already.
 */
const { Worker } = window;
const prepareRenderer = async () => {
    const module = await code;
    const worker = new Worker(new URL('renderer.js', import.meta.url), { type: 'module' });
    worker.postMessage(module);
    return worker;
};
let nextRenderer = prepareRenderer();
let renderer = null;
window.Worker = function PreparedWorker(...options) {
    const prepared = renderer;
    renderer = null;
    return prepared || new Worker(...options);
};

const CANVAS = 'stream';

// Above this, a better picture cannot be seen. In bits for each pixel.
const ENOUGH = 0.28;

const FAILURES = {
    network_error: 'The stream server cannot be reached. Check that port 8080 is open for TCP and UDP.',
    timeout: 'The stream server did not answer in time.',
    unauthorized: 'Your session has expired. Log in again.',
    server_error: 'The stream server reported an error. Its log has the details.',
    websocket: 'The connection was refused by the stream server.',
    protocol: 'This page and the server run different versions of Kyber. Reload the page.',
};
const STOPS = {
    decode_error: 'This browser could not decode the video. Choose H.264 and connect again.',
    controlplane_io_error: 'The connection was lost.',
    controlplane_timeout: 'The server stopped answering.',
    controlplane_closed: 'The server closed the stream.',
};

/** Codecs this browser decodes, and whether the graphics card does it. */
export async function videoCodecs() {
    await ready;
    const found = {};
    for (const { codec, hardware_acceleration: acceleration } of await supportedVideoCodecs()) {
        found[String(codec).toLowerCase()] ||= String(acceleration).includes('prefer-hardware') || acceleration === true;
    }
    return found;
}

export class Player {
    /**
     * ``on`` receives: playing(), reconnecting(attempt, max), muted(), ended(message or null).
     * ``ended`` is called exactly once, whatever stopped the stream.
     */
    constructor(container, on) {
        this.container = container;
        this.on = on;
        this.client = null;
        this.closed = false;
        this.failure = null;
        this.frames = [];
        this.resizer = new ResizeObserver(() => this.fit());
    }

    async start({ host, port, token, settings, volume }) {
        await ready;
        if (this.closed) return;
        const builder = new StreamingConfigBuilder();
        Object.assign(builder, {
            protocol: settings.transport === 'websocket' ? 'websocket' : 'kymux',
            kymux_video: 'gopstream', kymux_audio: 'unreliable_fec',
            bitrate: settings.bitrate || START, codec: settings.codec, audio_buffer: 80,
            gamepad_force_xbox360: true, clipboard: true, inputs: true, audio: true,
        });
        this.config = builder.build();
        this.bitrate = settings.bitrate || START;
        this.automatic = !settings.bitrate;
        this.rate = settings.rate;
        this.volume = volume;
        this.adapter = setInterval(() => this.adapt(), 1000);
        this.resizer.observe(this.container);
        const client = await Client.new(
            host, port, AuthCredentials.jwt(token), (name, event) => this.handle(name, event),
            true, 'live', (frame) => this.measure(frame), true);
        if (this.closed) {
            client.disconnect_and_stop(false).catch(() => {});
            return;
        }
        this.client = client;
        client.connect();
    }

    handle(name, event) {
        if (this.closed) return;
        switch (name) {
        case 'controlplane_connected':
            this.show();
            break;
        case 'controlplane_connect_failed':
            this.failure = FAILURES[event] || 'The connection failed.';
            // A wrong login never gets better by trying again.
            if (event === 'unauthorized') this.finish(this.failure, 'login');
            break;
        case 'authentication_required':
            this.finish(FAILURES.unauthorized, 'login');
            break;
        case 'reconnecting':
            this.on.reconnecting(event.attempt, event.maxAttempts);
            break;
        case 'reconnected':
            if (event.shouldRestartStreaming) this.show();
            else this.on.playing();
            break;
        case 'reconnection_failed':
            this.finish(this.failure || 'The connection was lost and could not be restored.');
            break;
        case 'streaming_started':
            this.failure = null;
            this.on.playing();
            this.client?.audio_set_volume(this.volume).catch(() => {});
            this.watchSound();
            break;
        case 'streaming_start_failed':
            this.finish('The server could not start the video. Its log has the details.');
            break;
        case 'streaming_stopped':
            // The server restarts its capture after a resolution change.
            this.show();
            break;
        case 'canvas_resized':
            this.size = [event.width, event.height];
            this.fit();
            break;
        case 'stopped': {
            const reason = event.reason();
            this.finish(reason === 'requested' ? null : this.failure || STOPS[reason] || 'The stream stopped.');
            break;
        }
        default:
        }
    }

    /** A canvas handed to the decoder cannot be used twice, so every start gets a new one. */
    async show() {
        const prepared = await nextRenderer;
        if (this.closed) return;
        renderer = prepared;
        const canvas = document.createElement('canvas');
        canvas.id = CANVAS;
        [canvas.width, canvas.height] = this.size || [1920, 1080];
        this.container.replaceChildren(canvas);
        this.fit();
        try {
            await this.client.start_streaming(CANVAS, this.config.clone());
            if (!renderer) nextRenderer = prepareRenderer();
        } catch (error) {
            this.finish(`The video could not start: ${error.message || error}`);
        }
    }

    fit() {
        const canvas = this.container.firstElementChild;
        if (!canvas) return;
        const [width, height] = this.size || [canvas.width, canvas.height];
        const scale = Math.min(this.container.clientWidth / width, this.container.clientHeight / height);
        canvas.style.width = `${Math.round(width * scale)}px`;
        canvas.style.height = `${Math.round(height * scale)}px`;
    }

    /** Browsers keep the sound off until a click. The audio output appears a little after the video. */
    async watchSound() {
        for (let i = 0; i < 50 && this.client && !this.closed; i += 1) {
            const state = await this.client.audio_try_resume().catch(() => AudioResumeState.Absent);
            if (state === AudioResumeState.Running) return;
            if (state === AudioResumeState.Suspended) {
                this.on.muted();
                return;
            }
            await new Promise((resolve) => setTimeout(resolve, 200));
        }
    }

    unmute() { return this.client?.audio_resume(); }

    setVolume(volume) {
        this.volume = volume;
        this.client?.audio_set_volume(volume).catch(() => {});
    }

    /** Change the bitrate of the running stream. 0 follows the connection. */
    setBitrate(bitrate) {
        this.automatic = !bitrate;
        this.adaptation = null;
        if (bitrate) this.apply(bitrate);
    }

    apply(bitrate) {
        this.bitrate = Math.round(bitrate);
        this.client?.set_bitrate(this.bitrate).catch(() => {});
    }

    /** Follow what the connection can carry. */
    adapt() {
        if (!this.automatic || !this.client || document.hidden) return;
        const { network, fps } = this.stats(1000);
        const [width, height] = this.size || [1920, 1080];
        this.adaptation ??= new Adaptation(width * height * this.rate * ENOUGH, this.rate);
        const wanted = this.adaptation.step(network, fps);
        if (Math.round(wanted) !== this.bitrate) this.apply(wanted);
    }

    /** Release every key held on the server. Kyber does it when the window loses the focus. */
    releaseKeys() { window.dispatchEvent(new Event('blur')); }

    measure(frame) {
        const shown = frame.displayed ?? frame.prepared;
        if (!shown || frame.skipped) return;
        const now = performance.now();
        this.frames.push({ now, ...frame, shown });
        while (this.frames.length && now - this.frames[0].now > 2000) this.frames.shift();
    }

    /** Averages of the last two seconds or less, in milliseconds. */
    stats(period = 2000) {
        const now = performance.now();
        const frames = this.frames.filter((frame) => now - frame.now < period);
        const average = (from, to) => {
            const values = frames.filter((f) => f[from] && f[to]).map((f) => (f[to] - f[from]) / 1000);
            return values.length ? values.reduce((a, b) => a + b, 0) / values.length : null;
        };
        return {
            fps: Math.round(frames.length * 1000 / period), size: this.size,
            total: average('acquired', 'shown'), encode: average('acquired', 'sent'),
            bitrate: this.bitrate, network: average('sent', 'received'), decode: average('received', 'shown'),
        };
    }

    stop() { this.finish(null); }

    finish(message, kind = 'error') {
        if (this.closed) return;
        this.closed = true;
        clearInterval(this.adapter);
        this.resizer.disconnect();
        const client = this.client;
        this.client = null;
        // The module must not be freed inside one of its own callbacks.
        setTimeout(() => client?.disconnect_and_stop(false).catch(() => {}), 0);
        this.container.replaceChildren();
        this.on.ended(message, kind);
    }
}
