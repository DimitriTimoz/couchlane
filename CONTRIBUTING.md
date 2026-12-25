## Tests

```bash
python3 -m unittest discover -s tests        # server
CHROME=/path/to/chrome node tests/ui.mjs     # hub, web client and desktop interface, needs Node 22
tests/desktop.sh                             # desktop client, needs Rust
docker build -t kyber-gaming:test .
tests/container/run.sh kyber-gaming:test     # the whole container, without a GPU
```

The same tests run for every pull request. Work on the interfaces without a container with
`python3 tests/dev_server.py`: it serves them with a real control API and simulated applications.

To run the desktop client during development:

```bash
scripts/prepare_kyclient_sidecar.sh macos    # or linux, windows
cd desktop-client && cargo tauri dev
```

## Releases

Set the same version in `VERSION`, `desktop-client/src-tauri/Cargo.toml` and
`desktop-client/src-tauri/tauri.conf.json`, then push the tag `v<version>`.

The desktop client only accepts updates signed with the key whose public half is in `tauri.conf.json`. The private half
is the repository secret `TAURI_SIGNING_PRIVATE_KEY`. Keep a copy of it in a safe place: without it, installed clients
cannot be updated anymore. A fork needs its own key (`cargo tauri signer generate`) and its own address in `update.rs`.

## Pull requests

1. Create a branch with a descriptive name.
2. Run the tests that concern your change.
3. Use conventional commits (`feat: ...`, `fix: ...`, `docs: ...`, `refactor: ...`).
4. Never add `.env` files, certificates or build output.
