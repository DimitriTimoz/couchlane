/* The bitrate that a connection can carry, found from what arrives. No browser code here. */

export const START = 12_000_000;
export const LOWEST = 3_000_000;
// Seconds a new bitrate needs before its effect is visible: the frames in the queue come first.
const SETTLE = 4;
const CLIMB = 3;
// Until the first bitrate that is too much, each step is a big one.
const FIRST_STEP = 1.5;
const STEP = 1.15;
// How long to stay below a bitrate that was too much, before trying it again.
const PATIENCE = 45;
// Milliseconds above the usual delay: maybe a queue, and one that nobody can play with. The
// clocks of both sides are compared again and again, which alone moves the delay by about 10.
const QUEUE = 20;
const URGENT = 100;
// The usual delay is the shortest one of this many seconds.
const MEMORY = 30;
// No way through a network is longer: with frames missing, a longer delay is a queue that was
// there from the start.
const LONGEST = 150;

/**
 * A connection that is too slow makes frames wait, so they travel longer, and very soon the
 * server skips some. Longer alone can be another way through the network, and fewer frames
 * alone a game that is too heavy: only both together mean that the bitrate is too high.
 *
 * Going down is quick, going up again is slow.
 */
export class Adaptation {
    /** ``highest`` is the bitrate that is worth it, ``rate`` the frames per second of the stream. */
    constructor(highest, rate) {
        this.rate = rate;
        this.highest = Math.max(LOWEST, highest);
        this.bitrate = Math.min(START, this.highest);
        this.recent = [];
        this.before = 0;
        this.smooth = 0;
        this.limit = Infinity;
        this.since = 0;
        this.silent = 0;
        this.urgent = false;
        this.first = true;
    }

    /**
     * Call once per second. ``network`` is the delay in milliseconds, or null when no frame could
     * be measured, and ``frames`` how many arrived per second. Returns the bitrate to use.
     */
    step(network, frames) {
        this.since += 1;
        // The first pictures of a stream say nothing yet.
        if (network === null && !this.recent.length) return this.bitrate;
        // Frames that waited arrive all at once.
        this.smooth = Math.max(Math.min(frames, this.rate), this.smooth * 0.99);
        this.silent = network === null ? this.silent + 1 : 0;
        if (network === null) {
            if (this.silent >= 2 && this.since >= SETTLE) this.lower(0.5);
            return this.bitrate;
        }
        this.recent = [...this.recent.slice(1 - MEMORY), network];
        const arrived = frames / this.smooth;
        const usual = Math.min(...this.recent, frames < this.rate * 0.9 ? LONGEST : Infinity);
        const more = network - usual;
        const urgent = more > URGENT;
        // A delay that already falls is the queue of the bitrate before, which empties.
        const falling = network < this.before * 0.95;
        this.before = network;
        if (more > QUEUE) {
            // When it turns out to be worse than it looked, there is no need to wait.
            const settled = this.since >= (urgent && !this.urgent ? 1 : SETTLE);
            if (settled && !falling && (urgent || arrived < 0.9)) {
                // The share of the frames that arrived is about the share that fits.
                this.lower(Math.min(0.7, Math.max(0.35, arrived)));
                this.urgent = urgent;
            }
        } else if (frames >= 10) {
            this.climb();
        }
        return this.bitrate;
    }

    climb() {
        this.urgent = false;
        const next = Math.min(this.highest, this.bitrate * (this.first ? FIRST_STEP : STEP));
        if (this.since < (next >= this.limit * 0.9 ? PATIENCE : CLIMB)) return;
        if (next >= this.limit) this.limit = Infinity;
        this.bitrate = next;
        this.since = 0;
    }

    lower(share) {
        this.first = false;
        this.limit = this.bitrate;
        this.bitrate = Math.max(LOWEST, this.bitrate * share);
        this.since = 0;
    }
}
