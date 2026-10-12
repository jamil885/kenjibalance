#![cfg_attr(all(target_os = "windows", not(debug_assertions)), windows_subsystem = "windows")]

fn main() {
    if std::env::args().any(|argument| argument == "--smoke-test") {
        match kenjibalance_desktop_lib::run_smoke_test() {
            Ok(summary) => {
                println!("{summary}");
                return;
            }
            Err(error) => {
                eprintln!("KENJIBALANCE_SMOKE_TEST_FAILED: {error}");
                std::process::exit(1);
            }
        }
    }

    kenjibalance_desktop_lib::run();
}
