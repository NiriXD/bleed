fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=bleed.exe.manifest");
    // Disable tauri-build's default asInvoker manifest and embed a single complete
    // Common Controls v6 + requireAdministrator manifest via appended RC content.
    let manifest = include_str!("bleed.exe.manifest");
    let rc = format!(
        "1 24\n{{\n{}\n}}\n",
        manifest
            .lines()
            .map(|l| format!("\"{}\"", l.replace('"', "\\\"")))
            .collect::<Vec<_>>()
            .join("\n")
    );
    let windows = tauri_build::WindowsAttributes::new_without_app_manifest()
        .append_rc_content(rc);
    let attrs = tauri_build::Attributes::new().windows_attributes(windows);
    tauri_build::try_build(attrs).expect("failed to run tauri-build");
}
