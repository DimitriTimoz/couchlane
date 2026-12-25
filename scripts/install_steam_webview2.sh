#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 || $# -gt 3 || ! $1 =~ ^[0-9]+$ ]]; then
    echo "Usage: install_steam_webview2.sh APP_ID [PROTON_DIRECTORY_NAME] [STEAM_RUNTIME_DIRECTORY_NAME]" >&2
    exit 2
fi

if [[ $(id -un) != gamer ]]; then
    echo "Run this command inside Couchlane as the gamer user." >&2
    exit 2
fi

app_id=$1
steam_library="${GAMES_DIR:-/games}/steam"
steamapps="$steam_library/steamapps"
compat_data="$steamapps/compatdata/$app_id"
prefix="$compat_data/pfx"
proton="$steamapps/common/${2:-Proton - Experimental}"
steam_runtime="$steamapps/common/${3:-SteamLinuxRuntime_4}"

if [[ ! -f "$prefix/system.reg" || ! -f "$prefix/user.reg" ]]; then
    echo "No Proton prefix for Steam app $app_id. Start the app once with Proton, then close it." >&2
    exit 1
fi

webview2_version() {
    local version executable
    while IFS= read -r version; do
        for executable in "$prefix"/drive_c/Program\ Files*/Microsoft/EdgeWebView/Application/"$version"/msedgewebview2.exe \
            "$prefix"/drive_c/users/*/AppData/Local/Microsoft/EdgeWebView/Application/"$version"/msedgewebview2.exe; do
            if [[ -f "$executable" ]]; then
                printf '%s\n' "$version"
                return 0
            fi
        done
    done < <(awk '
        /^\[/ {
            entry = tolower($0)
            client = index(entry, "microsoft\\\\edgeupdate\\\\clients\\\\{f3017226-fe2a-4295-8bdf-00c3a9a7e4c5}]")
        }
        client && /^"pv"="[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+"$/ {
            version = $0
            sub(/^"pv"="/, "", version)
            sub(/"$/, "", version)
            if (version != "0.0.0.0") print version
        }
    ' "$prefix/system.reg" "$prefix/user.reg")
    return 1
}

if version=$(webview2_version); then
    echo "WebView2 $version is already installed for Steam app $app_id."
    exit 0
fi

if [[ ! -x "$proton/proton" || ! -x "$steam_runtime/run" ]]; then
    echo "Proton or the Steam runtime could not be found. Pass the directories used by this shortcut." >&2
    exit 1
fi

exec 9>"$compat_data/.kyber-webview2.lock"
flock -x 9
if version=$(webview2_version); then
    echo "WebView2 $version is already installed for Steam app $app_id."
    exit 0
fi

installer_dir=$(mktemp -d)
trap 'rm -rf -- "$installer_dir"' EXIT
installer="$installer_dir/MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
curl --fail --silent --show-error --location --retry 2 --max-time 300 \
    --proto '=https' --proto-redir '=https' \
    'https://go.microsoft.com/fwlink/?linkid=2124701' --output "$installer"

export STEAM_COMPAT_DATA_PATH="$compat_data"
export STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.steam/debian-installation"
export STEAM_COMPAT_TOOL_PATHS="$proton:$steam_runtime"
export STEAM_COMPAT_LIBRARY_PATHS="$steam_library"
export SteamAppId="$app_id" SteamGameId="$app_id" DISPLAY="${DISPLAY:-:0}"

timeout 300 "$steam_runtime/run" -- "$proton/proton" run "$installer" /silent /install 9>&-

if ! version=$(webview2_version); then
    echo "The installer exited, but WebView2 could not be verified in the Proton prefix." >&2
    exit 1
fi
echo "Installed WebView2 $version for Steam app $app_id."
