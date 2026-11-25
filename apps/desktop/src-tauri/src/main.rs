#![cfg_attr(
    all(target_os = "windows", not(debug_assertions)),
    windows_subsystem = "windows"
)]

fn main() {
    if std::env::args().any(|argument| argument == "--smoke-test") {
        match kenjibalance_desktop_lib::run_smoke_test() {
            Ok(summary) => {
                #[cfg(any(not(windows), debug_assertions))]
                println!("{summary}");
                #[cfg(all(windows, not(debug_assertions)))]
                let _ = summary;
                return;
            }
            Err(error) => {
                #[cfg(any(not(windows), debug_assertions))]
                eprintln!("KENJIBALANCE_SMOKE_TEST_FAILED: {error}");
                #[cfg(all(windows, not(debug_assertions)))]
                let _ = error;
                std::process::exit(1);
            }
        }
    }

    kenjibalance_desktop_lib::run();
}
