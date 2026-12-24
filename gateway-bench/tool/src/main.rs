mod load;
mod mock;

#[tokio::main]
async fn main() {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    match arguments.first().map(String::as_str) {
        Some("mock") => mock::run(&arguments[1..]).await,
        Some("load") => load::run(&arguments[1..]).await,
        _ => {
            eprintln!("usage: tool mock|load [--name value]...");
            std::process::exit(2);
        }
    }
}

pub fn option(arguments: &[String], name: &str, fallback: &str) -> String {
    arguments
        .windows(2)
        .rfind(|pair| pair[0] == format!("--{name}"))
        .map_or_else(|| fallback.to_owned(), |pair| pair[1].clone())
}

pub fn number(arguments: &[String], name: &str, fallback: u64) -> u64 {
    option(arguments, name, &fallback.to_string()).parse().unwrap_or(fallback)
}
