fn main() {
    if std::env::args().any(|argument| argument == "--smoke-test") {
        match ledgeria_desktop_lib::run_smoke_test() {
            Ok(summary) => {
                println!("{summary}");
                return;
            }
            Err(error) => {
                eprintln!("LEDGERIA_SMOKE_TEST_FAILED: {error}");
                std::process::exit(1);
            }
        }
    }

    ledgeria_desktop_lib::run();
}
