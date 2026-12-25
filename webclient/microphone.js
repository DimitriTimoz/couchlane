/* The microphone of this device, for the games. */

import { request } from './server.js';

// Pieces that wait longer than this, in units of 10 ms, are too late to be heard.
const MAX_WAITING = 25;
const MAX_FAILURES = 5;

export class Microphone {
    /** ``onEnd(message)`` is called when it stops by itself. */
    constructor(onEnd) {
        this.onEnd = onEnd;
        this.stream = null;
        this.context = null;
    }

    get on() { return Boolean(this.stream); }

    async start() {
        if (this.on) return;
        let stream;
        try {
            stream = await navigator.mediaDevices.getUserMedia({
                audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
            });
        } catch (error) {
            throw new Error(error.name === 'NotFoundError' ? 'This device has no microphone.'
                : 'The browser does not give access to the microphone. Allow it in the settings of this page.');
        }
        this.stream = stream;
        stream.getAudioTracks()[0].addEventListener('ended', () => this.fail(stream, 'The microphone was disconnected.'));
        const context = this.context = new AudioContext();
        const waiting = [];
        let wake = () => {};
        try {
            await context.audioWorklet.addModule(new URL('microphone_worklet.js', import.meta.url));
            const recorder = new AudioWorkletNode(context, 'recorder', { numberOfOutputs: 0, channelCount: 1, channelCountMode: 'explicit' });
            recorder.port.onmessage = ({ data }) => {
                waiting.push(data);
                if (waiting.length > MAX_WAITING) waiting.shift();
                wake();
            };
            context.createMediaStreamSource(stream).connect(recorder);
            await context.resume();
        } catch {
            this.stop();
            throw new Error('The microphone could not be started.');
        }
        this.send(stream, waiting, context.sampleRate, () => new Promise((resolve) => { wake = resolve; }));
    }

    /** One request after the other, each with what was recorded during the last one. */
    async send(stream, waiting, rate, news) {
        let failures = 0;
        while (this.stream === stream) {
            if (!waiting.length) {
                await news();
                continue;
            }
            const pieces = waiting.splice(0);
            try {
                await request('POST', `/api/microphone?rate=${rate}`, { raw: new Blob(pieces) });
                failures = 0;
            } catch (error) {
                failures += 1;
                if (failures >= MAX_FAILURES || error.refused) this.fail(stream, error.message);
                else await new Promise((resolve) => setTimeout(resolve, 300));
            }
        }
    }

    fail(stream, message) {
        if (this.stream !== stream) return;
        this.stop();
        this.onEnd(message);
    }

    stop() {
        this.stream?.getTracks().forEach((track) => track.stop());
        this.context?.close().catch(() => {});
        this.stream = this.context = null;
    }
}
