// Puts the icon and the version into the Windows exe.
fn main() {
    #[cfg(windows)]
    {
        let mut res = winres::WindowsResource::new();
        res.set_icon("assets/icon.ico");
        res.set("ProductName", "AI World");
        res.set("FileDescription", "AI World — симулятор жизни города");
        res.set("CompanyName", "AI World");
        if let Ok(v) = std::env::var("AIWORLD_VERSION") {
            res.set("ProductVersion", &v);
            res.set("FileVersion", &v);
        }
        if let Err(e) = res.compile() {
            println!("cargo:warning=icon not embedded: {e}");
        }
    }
}
