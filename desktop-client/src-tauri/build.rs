use std::{fs, path::Path};

/// The ROM library, the fonts and the colours are the same files as in the web client.
fn main() {
    let shared = Path::new("../../shared");
    copy(shared, Path::new("../ui/shared"));
    println!("cargo:rerun-if-changed={}", shared.display());
    tauri_build::build()
}

fn copy(from: &Path, to: &Path) {
    fs::create_dir_all(to).expect("ui/shared cannot be created");
    for entry in fs::read_dir(from).expect("the shared folder is missing").flatten() {
        let target = to.join(entry.file_name());
        if entry.path().is_dir() {
            copy(&entry.path(), &target);
        } else if fs::read(&target).ok() != fs::read(entry.path()).ok() {
            fs::copy(entry.path(), &target).expect("a shared file cannot be copied");
        }
    }
}
