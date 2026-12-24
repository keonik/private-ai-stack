mod config;
mod json;
mod proxy;
mod state;

use std::sync::{Arc, Mutex};
use std::time::Instant;
use axum::serve::ListenerExt;
use tokio::io::AsyncWriteExt;
use tokio::sync::mpsc;

async fn write_usage(path: String, mut lines: mpsc::Receiver<String>) {
    let file = tokio::fs::OpenOptions::new().create(true).append(true).open(&path).await;
    let Ok(mut file) = file else {
        eprintln!("cannot open usage log {path}");
        while lines.recv().await.is_some() {}
        return;
    };
    let mut batch = String::with_capacity(65536);
    while let Some(line) = lines.recv().await {
        batch.clear();
        batch.push_str(&line);
        while batch.len() < 65536 {
            let Ok(more) = lines.try_recv() else { break };
            batch.push_str(&more);
        }
        if file.write_all(batch.as_bytes()).await.is_err() || file.flush().await.is_err() {
            eprintln!("cannot write usage log");
        }
    }
}

async fn serve(config: config::Config) -> std::io::Result<()> {
    let listener = tokio::net::TcpListener::bind(("0.0.0.0", config.listen_port)).await?;
    let listener = listener.tap_io(|stream| {
        let _ = stream.set_nodelay(true);
    });
    let (usage, lines) = mpsc::channel(10000);
    tokio::spawn(write_usage(config.usage_log.clone(), lines));
    let client = reqwest::Client::builder().no_proxy().redirect(reqwest::redirect::Policy::none()).build().map_err(std::io::Error::other)?;
    let state = Mutex::new(state::State::new(config.providers.len(), config.rate_limits.len()));
    let app = Arc::new(proxy::App { config, client, state, usage, started: Instant::now() });
    let router = axum::Router::new().fallback(proxy::handle).with_state(app);
    let mut terminate = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())?;
    tokio::select! {
        served = async { axum::serve(listener, router).await } => served,
        _ = terminate.recv() => Ok(()),
    }
}

#[tokio::main]
async fn main() -> std::process::ExitCode {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let [path] = arguments.as_slice() else {
        eprintln!("usage: gateway CONFIG");
        return std::process::ExitCode::from(2);
    };
    match config::load(path) {
        Ok(config) => match serve(config).await {
            Ok(()) => std::process::ExitCode::SUCCESS,
            Err(error) => {
                eprintln!("{error}");
                std::process::ExitCode::FAILURE
            }
        },
        Err(message) => {
            eprintln!("{message}");
            std::process::ExitCode::from(2)
        }
    }
}
