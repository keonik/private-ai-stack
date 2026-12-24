use axum::body::{Body, Bytes};
use axum::extract::State;
use axum::http::{HeaderValue, Request, Response, StatusCode, header};
use axum::serve::ListenerExt;
use serde_json::{Value, json};
use std::sync::{Arc, Mutex};
use std::time::Duration;

#[derive(Default)]
struct Mock {
    latency: Duration,
    interval: Duration,
    chunks: u64,
    status: u16,
    seen: Mutex<Vec<Value>>,
}

fn reply(status: u16, content_type: &'static str, body: impl Into<Body>) -> Response<Body> {
    let mut response = Response::new(body.into());
    *response.status_mut() = StatusCode::from_u16(status).unwrap_or(StatusCode::OK);
    response.headers_mut().insert(header::CONTENT_TYPE, HeaderValue::from_static(content_type));
    response
}

fn usage() -> Value {
    json!({"prompt_tokens": 21, "completion_tokens": 20, "total_tokens": 41})
}

fn chunk(model: &str, delta: Value, finish: Value) -> String {
    let body = json!({"id": "chatcmpl-mock", "object": "chat.completion.chunk", "created": 0, "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]});
    format!("data: {body}\n\n")
}

fn stream(mock: &Mock, model: &str, with_usage: bool) -> Response<Body> {
    let mut events = vec![chunk(model, json!({"role": "assistant", "content": ""}), Value::Null)];
    for _ in 0..mock.chunks {
        events.push(chunk(model, json!({"content": "word "}), Value::Null));
    }
    events.push(chunk(model, json!({}), json!("stop")));
    if with_usage {
        let body = json!({"id": "chatcmpl-mock", "object": "chat.completion.chunk", "created": 0, "model": model, "choices": [], "usage": usage()});
        events.push(format!("data: {body}\n\n"));
    }
    events.push("data: [DONE]\n\n".to_owned());
    let interval = mock.interval;
    let body = futures_util::stream::unfold((events.into_iter(), true), move |(mut events, first)| async move {
        let event = events.next()?;
        if !first && !interval.is_zero() {
            tokio::time::sleep(interval).await;
        }
        Some((Ok::<_, std::io::Error>(Bytes::from(event)), (events, false)))
    });
    reply(200, "text/event-stream", Body::from_stream(body))
}

async fn handle(State(mock): State<Arc<Mock>>, request: Request<Body>) -> Response<Body> {
    let (parts, body) = request.into_parts();
    let path = parts.uri.path().to_owned();
    let body = axum::body::to_bytes(body, usize::MAX).await.unwrap_or_default();
    if path == "/__seen" {
        let seen = mock.seen.lock().map(|mut seen| std::mem::take(&mut *seen)).unwrap_or_default();
        return reply(200, "application/json", Value::from(seen).to_string());
    }
    let parsed: Value = serde_json::from_slice(&body).unwrap_or(Value::Null);
    let headers: serde_json::Map<String, Value> = parts.headers.iter().map(|(n, v)| (n.to_string(), v.to_str().unwrap_or("").into())).collect();
    if let Ok(mut seen) = mock.seen.lock() {
        if seen.len() >= 20 {
            seen.remove(0);
        }
        let summary = if body.len() < 4096 { String::from_utf8_lossy(&body).into_owned() } else { format!("{} bytes", body.len()) };
        seen.push(json!({"path": path, "headers": headers, "body": summary}));
    }
    if !path.starts_with("/v1/") || path == "/v1/models" {
        return reply(200, "application/json", json!({"object": "list", "data": []}).to_string());
    }
    tokio::time::sleep(mock.latency).await;
    if mock.status != 200 {
        return reply(mock.status, "application/json", json!({"error": {"message": "mock failure", "type": "server_error"}}).to_string());
    }
    let model = parsed["model"].as_str().unwrap_or("mock");
    match path.as_str() {
        "/v1/chat/completions" if parsed["stream"] == true => stream(&mock, model, parsed["stream_options"]["include_usage"] == true),
        "/v1/chat/completions" => reply(200, "application/json", json!({"id": "chatcmpl-mock", "object": "chat.completion", "created": 0, "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "word ".repeat(20)}, "finish_reason": "stop"}], "usage": usage()}).to_string()),
        "/v1/embeddings" => reply(200, "application/json", json!({"object": "list", "model": model,
            "data": [{"object": "embedding", "index": 0, "embedding": vec![0.012_345_678_f64; 768]}],
            "usage": {"prompt_tokens": 3, "total_tokens": 3}}).to_string()),
        "/v1/audio/speech" => reply(200, "audio/wav", vec![0u8; 90_000]),
        "/v1/audio/transcriptions" => reply(200, "application/json", json!({"text": "mock transcript"}).to_string()),
        _ => reply(404, "application/json", "{}"),
    }
}

pub async fn run(arguments: &[String]) {
    let mock = Arc::new(Mock {
        latency: Duration::from_millis(crate::number(arguments, "latency-ms", 20)),
        interval: Duration::from_millis(crate::number(arguments, "interval-ms", 5)),
        chunks: crate::number(arguments, "chunks", 20),
        status: u16::try_from(crate::number(arguments, "status", 200)).unwrap_or(200),
        seen: Mutex::default(),
    });
    let port = u16::try_from(crate::number(arguments, "port", 9000)).unwrap_or(9000);
    let Ok(listener) = tokio::net::TcpListener::bind(("0.0.0.0", port)).await else {
        eprintln!("cannot listen on {port}");
        std::process::exit(1);
    };
    let listener = listener.tap_io(|stream| {
        let _ = stream.set_nodelay(true);
    });
    let router = axum::Router::new().fallback(handle).layer(axum::extract::DefaultBodyLimit::disable()).with_state(mock);
    if axum::serve(listener, router).await.is_err() {
        std::process::exit(1);
    }
}
