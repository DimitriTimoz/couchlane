// Test of the automatic bitrate against a simulated connection: node tests/adapt.mjs
import assert from 'node:assert/strict';
import { Adaptation, LOWEST, START } from '../webclient/adapt.js';

/** A connection with a buffer: too much data waits in it, and once it is full frames are skipped. */
function play(control, seconds, capacity, { delay = 4, measured = true } = {}) {
    control.queue ??= 0;
    const rates = [];
    for (let i = 0; i < seconds; i += 1) {
        const room = capacity * 0.5;
        const wanted = control.queue + control.bitrate - capacity;
        const skipped = Math.max(0, wanted - room);
        control.queue = Math.min(room, Math.max(0, wanted));
        const frames = 60 * (1 - skipped / control.bitrate);
        rates.push(control.step(measured ? delay + control.queue / capacity * 1000 : null, frames));
    }
    return rates;
}
const HIGHEST = 35_000_000;

const tests = {
    'a good connection gets the best picture and keeps it'() {
        const rates = play(new Adaptation(HIGHEST, 60), 60, 1e9);
        assert.equal(rates.at(-1), HIGHEST);
    },
    'a slow connection is found within seconds'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 10, 1e9);
        const rates = play(control, 60, 10e6);
        assert.ok(rates[8] <= 11e6, `${rates.slice(0, 13)}`);
        const over = rates.slice(15).filter((rate) => rate > 10e6).length;
        assert.ok(over < 6, `${over} seconds of ${rates.length} are too much`);
        assert.ok(Math.min(...rates) > 5e6, `${rates}`);
    },
    'a connection that is slow from the start'() {
        const control = new Adaptation(HIGHEST, 60);
        control.queue = 2e6;
        const rates = play(control, 60, 4e6, { delay: 60 });
        assert.ok(rates[12] < 5e6, `${rates}`);
    },
    'it goes down when nothing can be measured'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 10, 1e9);
        assert.equal(play(control, 30, 10e6, { measured: false }).at(-1), LOWEST);
    },
    'it recovers'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 10, 1e9);
        play(control, 30, 10e6);
        assert.equal(play(control, 240, 1e9).at(-1), HIGHEST);
    },
    'a longer way is not a slow connection'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 20, 1e9);
        assert.equal(Math.min(...play(control, 90, 1e9, { delay: 60 })), HIGHEST);
    },
    'a slow connection with a longer way is a slow connection'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 20, 1e9);
        const rates = play(control, 90, 10e6, { delay: 60 });
        const over = rates.slice(15).filter((rate) => rate > 11e6).length;
        assert.ok(over < 12, `${over}: ${rates.map((rate) => Math.round(rate / 1e6))}`);
    },
    'frames that waited do not make the next ones look few'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 20, 1e9);
        control.step(60, 117);
        for (let i = 0; i < 20; i += 1) assert.equal(control.step(60, 60), HIGHEST);
    },
    'a game that becomes slower is not a slow connection'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 20, 1e9);
        for (let i = 0; i < 60; i += 1) assert.equal(control.step(4, 25), HIGHEST);
    },
    'a clock that is corrected is not a slow connection'() {
        const control = new Adaptation(HIGHEST, 60);
        play(control, 20, 1e9);
        play(control, 10, 1e9, { delay: -8 });
        assert.equal(play(control, 60, 1e9).at(-1), HIGHEST);
        assert.equal(Math.min(...play(control, 60, 1e9)), HIGHEST);
    },
    'nothing changes before the first picture'() {
        const control = new Adaptation(HIGHEST, 60);
        for (let i = 0; i < 20; i += 1) assert.equal(control.step(null, 0), START);
    },
    'never below the lowest, and never above a small picture'() {
        const control = new Adaptation(8e6, 60);
        assert.equal(control.bitrate, 8e6);
        assert.ok(play(control, 60, 1e6).every((rate) => rate >= LOWEST));
    },
};
for (const [name, test] of Object.entries(tests)) {
    test();
    console.log(`ok    ${name}`);
}
