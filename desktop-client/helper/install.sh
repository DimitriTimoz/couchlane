#!/bin/sh
# Install the controller helper on a Mac, or remove it. The desktop client runs this as root, after macOS has
# asked for the password. Usage: install.sh PROGRAM | install.sh remove
set -eu

name=io.github.dimitritimoz.couchlane.controller
program=/Library/PrivilegedHelperTools/couchlane-controller
service=/Library/LaunchDaemons/$name.plist
PATH=/usr/bin:/bin:/usr/sbin:/sbin
umask 022

launchctl bootout "system/$name" 2>/dev/null || true
if [ "${1:?Usage: $0 PROGRAM | remove}" = remove ]; then
    rm -f "$program" "$service" /var/run/couchlane-controller.sock /var/run/couchlane-controller.lock
    exit 0
fi

mkdir -p /Library/PrivilegedHelperTools
# Only root can change what runs as root.
install -o root -g wheel -m 755 "$1" "$program.new"
xattr -c "$program.new"
mv -f "$program.new" "$program"
cat >"$service" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$name</string>
    <key>ProgramArguments</key><array><string>$program</string></array>
    <key>Sockets</key><dict><key>Player</key><dict>
        <key>SockPathName</key><string>/var/run/couchlane-controller.sock</string>
        <key>SockPathMode</key><integer>438</integer>
    </dict></dict>
    <key>inetdCompatibility</key><dict><key>Wait</key><false/></dict>
    <!-- Otherwise macOS slows it down like work in the background. -->
    <key>ProcessType</key><string>Interactive</string>
    <key>StandardErrorPath</key><string>/dev/null</string>
</dict>
</plist>
PLIST
chown root:wheel "$service"
chmod 644 "$service"
# The previous one may take a moment to leave.
for _ in 1 2 3 4 5; do
    if launchctl bootstrap system "$service" 2>/dev/null; then exit 0; fi
    sleep 1
done
launchctl bootstrap system "$service"
