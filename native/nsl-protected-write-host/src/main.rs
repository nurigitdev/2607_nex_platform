#![forbid(unsafe_code)]
fn main() {
    std::panic::set_hook(Box::new(|_| {}));
    let ok = std::panic::catch_unwind(|| {
        let args: Vec<_> = std::env::args_os().skip(1).collect();
        if args.len() != 2 || args[0] != "--profile" {
            return false;
        }
        nex_nsl_protected_write_host::serve(
            &mut std::io::stdin().lock(),
            &mut std::io::stdout().lock(),
            std::path::Path::new(&args[1]),
        )
        .is_ok()
    })
    .unwrap_or(false);
    if !ok {
        eprintln!("Protected WRITE input rejected");
        std::process::exit(1)
    }
}
