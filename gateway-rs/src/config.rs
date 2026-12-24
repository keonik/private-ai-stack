use serde::Deserialize;

#[derive(Deserialize)]
pub struct Provider {
    pub name: String,
    pub base_url: String,
    pub api_key: String,
    pub max_retries: u64,
    pub breaker_failures: u64,
    pub breaker_open_s: u64,
    pub breaker_slow_ms: u64,
}

#[derive(Deserialize)]
pub struct Target {
    pub provider: String,
    pub model: String,
}

#[derive(Deserialize)]
pub struct Model {
    pub name: String,
    pub attempt_timeout_s: u64,
    pub targets: Vec<Target>,
}

#[derive(Deserialize)]
pub struct Key {
    pub name: String,
    pub sha256: String,
    pub user_path: String,
    pub allowed_models: Vec<String>,
}

#[derive(Deserialize)]
pub struct RateLimit {
    pub user_path: String,
    pub requests_per_minute: u64,
}

#[derive(Deserialize)]
pub struct Config {
    pub listen_port: u16,
    pub master_key: String,
    pub usage_log: String,
    pub timeout_s: u64,
    pub providers: Vec<Provider>,
    pub models: Vec<Model>,
    pub keys: Vec<Key>,
    pub rate_limits: Vec<RateLimit>,
}

pub fn expand(text: &str) -> Result<String, String> {
    let mut out = String::with_capacity(text.len());
    let mut rest = text;
    while let Some(open) = rest.find("${") {
        out.push_str(&rest[..open]);
        let after = &rest[open + 2..];
        let close = after.find('}').ok_or("unterminated variable")?;
        let name = &after[..close];
        out.push_str(&std::env::var(name).map_err(|_| format!("{name} is not set"))?);
        rest = &after[close + 1..];
    }
    out.push_str(rest);
    Ok(out)
}

pub fn load(path: &str) -> Result<Config, String> {
    let text = std::fs::read_to_string(path).map_err(|_| format!("cannot read {path}"))?;
    serde_json::from_str(&expand(&text)?).map_err(|error| format!("config does not match the format: {error}"))
}
