/* Gives the page what the microphone records, in pieces of 10 ms. */
class Recorder extends AudioWorkletProcessor {
    constructor() {
        super();
        this.piece = new Int16Array(Math.round(sampleRate / 100));
        this.filled = 0;
    }

    process([[samples]]) {
        for (const sample of samples || []) {
            this.piece[this.filled] = Math.max(-1, Math.min(1, sample)) * 32767;
            this.filled += 1;
            if (this.filled === this.piece.length) {
                this.port.postMessage(this.piece.slice());
                this.filled = 0;
            }
        }
        return true;
    }
}
registerProcessor('recorder', Recorder);
