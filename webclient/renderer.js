/* The worker that draws the pictures. The first message is the compiled module, see player.js. */

import init, { VideoRendererWorkerCtx } from './kyclient_wasm.js';

self.onmessage = ({ data }) => {
    const context = init({ module_or_path: data }).then(() => VideoRendererWorkerCtx.new());
    self.onmessage = async (event) => (await context).on_message(event);
};
