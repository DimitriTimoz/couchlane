//! Wired Xbox controllers on a Mac. The system has no driver for many of them, so applications
//! talk to them over USB, and only one application can hold a controller at a time.

/// Subclass and protocol of the USB interface: Xbox One and newer, then Xbox 360.
const INTERFACES: [(&str, &str); 2] = [("71", "208"), ("93", "1")];

/// The application that holds a controller, from the USB devices listed by "ioreg".
fn owner_in(listing: &str) -> Option<String> {
    listing.split("<class IOUSBHostDevice,").skip(1).find_map(|device| {
        let values = |key: &str| {
            let key = format!("\"{key}\" = ");
            device.lines().filter_map(move |line| line.split_once(&key).map(|(_, value)| value.trim())).collect::<Vec<_>>()
        };
        let (subclasses, protocols) = (values("bInterfaceSubClass"), values("bInterfaceProtocol"));
        if !INTERFACES.iter().any(|(subclass, protocol)| subclasses.contains(subclass) && protocols.contains(protocol)) {
            return None;
        }
        // Drivers of the system are listed without a process: "pid 740, Steam" is an application.
        values("UsbExclusiveOwner").into_iter().find_map(|owner| {
            let (_, name) = owner.trim_matches('"').strip_prefix("pid ")?.split_once(", ")?;
            let name = name.split(" Helper").next().unwrap_or(name).trim();
            (!name.is_empty()).then(|| name.to_string())
        })
    })
}

/// The name of the other application that uses the controller, or None. Asked while no stream is open.
pub fn owner() -> Option<String> {
    if !cfg!(target_os = "macos") {
        return None;
    }
    let output = std::process::Command::new("/usr/sbin/ioreg").args(["-r", "-c", "IOUSBHostDevice", "-l", "-w0"]).output().ok()?;
    owner_in(&String::from_utf8_lossy(&output.stdout))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn listing(subclass: u8, protocol: u8, owner: &str) -> String {
        format!(r#"
+-o Hub@01000000  <class IOUSBHostDevice, id 0x1, registered>
  |   "UsbExclusiveOwner" = "pid 5, Something else"
  +-o Controller@01100000  <class IOUSBHostDevice, id 0x2, registered>
  | | "bDeviceClass" = 255
  | +-o IOUSBHostInterface@0  <class IOUSBHostInterface, id 0x3>
  |     "bInterfaceSubClass" = {subclass}
  |     "bInterfaceProtocol" = {protocol}
  |     {owner}
"#)
    }

    #[test]
    fn finds_who_holds_the_controller() {
        let held = |name: &str| format!("\"UsbExclusiveOwner\" = \"{name}\"");
        for (subclass, protocol, owner, expected) in [
            (71, 208, held("pid 740, T3 Code (Beta)"), Some("T3 Code (Beta)")),
            (93, 1, held("pid 9, Google Chrome Helper (GPU)"), Some("Google Chrome")),
            (71, 208, held("AppleUSB20Hub"), None),
            (71, 208, String::new(), None),
            (0, 0, held("pid 740, Steam"), None),
        ] {
            assert_eq!(owner_in(&listing(subclass, protocol, &owner)).as_deref(), expected, "{subclass} {owner}");
        }
        assert_eq!(owner_in(""), None);
    }

    #[test]
    #[ignore = "needs a controller that another application uses"]
    fn finds_the_real_one() {
        println!("{:?}", owner());
        assert!(owner().is_some());
    }
}
