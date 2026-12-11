#![forbid(unsafe_code)]
fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    let result = std::panic::catch_unwind(run).unwrap_or(Err(nsl_cli::RunnerError(
        nsl_cli::RunnerErrorKind::Internal,
    )));
    if let Err(error) = result {
        eprintln!("nex-nsl-limited-read-host: {:?}", error.0);
        std::process::exit(1);
    }
}
fn run() -> Result<(), nsl_cli::RunnerError> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if args.len() == 2 && args[0] == "--profile" {
        nex_nsl_limited_read_host::ReadHost::load(std::path::Path::new(&args[1])).and_then(|host| {
            nsl_cli::serve_one(
                &mut std::io::stdin().lock(),
                &mut std::io::stdout().lock(),
                &host,
            )
        })
    } else {
        Err(nsl_cli::RunnerError(nsl_cli::RunnerErrorKind::Usage))
    }
}
