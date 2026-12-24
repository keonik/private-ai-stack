use futures_util::StreamExt;
use serde_json::json;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

struct Plan {
    client: reqwest::Client,
    url: String,
    key: String,
    body: Vec<u8>,
    expect: &'static str,
}

struct Sample {
    first_ms: f64,
    total_ms: f64,
}

async fn send(plan: &Plan, due: Instant) -> Option<Sample> {
    let response = plan
        .client
        .post(&plan.url)
        .bearer_auth(&plan.key)
        .header("content-type", "application/json")
        .body(plan.body.clone())
        .send()
        .await
        .ok()?;
    if response.status().as_u16() != 200 {
        return None;
    }
    let mut chunks = response.bytes_stream();
    let mut first = None;
    let mut received = Vec::new();
    while let Some(chunk) = chunks.next().await {
        let chunk = chunk.ok()?;
        first.get_or_insert_with(|| due.elapsed());
        received.extend_from_slice(&chunk);
    }
    let total = due.elapsed();
    received.windows(plan.expect.len()).any(|w| w == plan.expect.as_bytes()).then(|| Sample {
        first_ms: first.unwrap_or(total).as_secs_f64() * 1000.0,
        total_ms: total.as_secs_f64() * 1000.0,
    })
}

fn body_of(scenario: &str, model: &str) -> (&'static str, Vec<u8>, &'static str) {
    let text = "Summarise the termination clause in one sentence. ".repeat(16);
    match scenario {
        "embed" => ("/v1/embeddings", json!({"model": "local/embed", "input": "ping"}).to_string().into_bytes(), "\"embedding\""),
        "stream" => (
            "/v1/chat/completions",
            json!({"model": model, "stream": true, "stream_options": {"include_usage": true}, "messages": [{"role": "user", "content": text}]}).to_string().into_bytes(),
            "[DONE]",
        ),
        "image" => (
            "/v1/chat/completions",
            json!({"model": model, "max_tokens": 32, "messages": [{"role": "user", "content": [
                {"type": "text", "text": "Read the characters."},
                {"type": "image_url", "image_url": {"url": format!("data:image/png;base64,{}", "iVBORw0KGgoAAAAN".repeat(7300))}}]}]})
            .to_string()
            .into_bytes(),
            "\"choices\"",
        ),
        _ => ("/v1/chat/completions", json!({"model": model, "messages": [{"role": "user", "content": text}]}).to_string().into_bytes(), "\"choices\""),
    }
}

fn percentile(sorted: &[f64], q: f64) -> f64 {
    if sorted.is_empty() {
        return f64::NAN;
    }
    let index = ((sorted.len() as f64) * q).ceil() as usize;
    sorted[index.clamp(1, sorted.len()) - 1]
}

pub async fn run(arguments: &[String]) {
    let scenario = crate::option(arguments, "scenario", "chat");
    let (path, body, expect) = body_of(&scenario, &crate::option(arguments, "model", "local/chat"));
    let Ok(client) = reqwest::Client::builder().no_proxy().timeout(Duration::from_secs(30)).build() else {
        std::process::exit(1);
    };
    let plan = Arc::new(Plan {
        client,
        url: format!("{}{path}", crate::option(arguments, "url", "http://127.0.0.1:8080")),
        key: crate::option(arguments, "key", "sk-bench"),
        body,
        expect,
    });
    let concurrency = crate::number(arguments, "concurrency", 8);
    let rate = crate::number(arguments, "rate", 0);
    let duration = Duration::from_secs(crate::number(arguments, "seconds", 10));
    let failed = Arc::new(AtomicU64::new(0));
    let issued = Arc::new(AtomicU64::new(0));
    let start = Instant::now();
    let workers: Vec<_> = (0..concurrency)
        .map(|_| {
            let (plan, failed, issued) = (plan.clone(), failed.clone(), issued.clone());
            tokio::spawn(async move {
                let mut samples = Vec::new();
                loop {
                    let due = if rate > 0 {
                        let slot = issued.fetch_add(1, Ordering::Relaxed);
                        let due = start + Duration::from_secs_f64(slot as f64 / rate as f64);
                        if due >= start + duration {
                            break;
                        }
                        tokio::time::sleep_until(due.into()).await;
                        due
                    } else {
                        if start.elapsed() >= duration {
                            break;
                        }
                        Instant::now()
                    };
                    match send(&plan, due).await {
                        Some(sample) => samples.push(sample),
                        None => {
                            failed.fetch_add(1, Ordering::Relaxed);
                        }
                    }
                }
                samples
            })
        })
        .collect();
    let mut samples = Vec::new();
    for worker in workers {
        samples.extend(worker.await.unwrap_or_default());
    }
    let seconds = start.elapsed().as_secs_f64();
    let mut first: Vec<f64> = samples.iter().map(|s| s.first_ms).collect();
    let mut total: Vec<f64> = samples.iter().map(|s| s.total_ms).collect();
    first.sort_by(f64::total_cmp);
    total.sort_by(f64::total_cmp);
    println!(
        "{}",
        json!({"ok": samples.len(), "failed": failed.load(Ordering::Relaxed), "seconds": seconds,
            "rps": samples.len() as f64 / seconds,
            "first_p50": percentile(&first, 0.5), "first_p99": percentile(&first, 0.99),
            "total_p50": percentile(&total, 0.5), "total_p99": percentile(&total, 0.99)})
    );
}
