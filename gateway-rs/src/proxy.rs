use crate::config::{Config, Key};
use crate::json;
use crate::state::{Allowance, ENDPOINTS, State};
use axum::body::{Body, Bytes};
use axum::extract::State as Shared;
use axum::http::{HeaderMap, HeaderValue, Method, Request, Response, StatusCode, header};
use futures_util::{FutureExt, Stream, StreamExt};
use sha2::{Digest, Sha256};
use std::pin::Pin;
use std::sync::{Arc, Mutex};
use std::task::{Context, Poll};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use tokio::sync::mpsc;

const TAIL_KEEP: usize = 4096;
const MAX_BODY: usize = 26_214_400;

pub struct App {
    pub config: Config,
    pub client: reqwest::Client,
    pub state: Mutex<State>,
    pub usage: mpsc::Sender<String>,
    pub started: Instant,
}

impl App {
    fn now_ns(&self) -> u64 {
        u64::try_from(self.started.elapsed().as_nanos()).unwrap_or(u64::MAX)
    }

    fn state(&self) -> std::sync::MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(std::sync::PoisonError::into_inner)
    }
}

struct Caller {
    name: String,
    user_path: String,
    allowed: Vec<String>,
    client: String,
}

impl Caller {
    fn may_use(&self, model: &str) -> bool {
        self.allowed.is_empty() || self.allowed.iter().any(|name| name == model)
    }
}

struct Record {
    app: Arc<App>,
    caller: Caller,
    endpoint: usize,
    model: String,
    provider: String,
    upstream_model: String,
    status: u16,
    stream: bool,
    started: Instant,
}

impl Record {
    fn finish(&self, tail: &[u8]) {
        let took = self.started.elapsed();
        let endpoint = ENDPOINTS[self.endpoint];
        let labels = format!(
            "endpoint={},model={},provider={},status_code=\"{}\"",
            quoted(endpoint),
            quoted(&self.model),
            quoted(&self.provider),
            self.status
        );
        self.app.state().observe(labels, self.endpoint, u64::try_from(took.as_nanos()).unwrap_or(u64::MAX));
        let ts = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_millis();
        let line = format!(
            "{{\"ts\":{ts},\"key\":{},\"user_path\":{},\"client\":{},\"endpoint\":{},\"model\":{},\"provider\":{},\"upstream_model\":{},\"status\":{},\"duration_ms\":{},\"stream\":{},\"prompt_tokens\":{},\"completion_tokens\":{}}}\n",
            quoted(&self.caller.name),
            quoted(&self.caller.user_path),
            quoted(&self.caller.client),
            quoted(endpoint),
            quoted(&self.model),
            quoted(&self.provider),
            quoted(&self.upstream_model),
            self.status,
            took.as_millis(),
            self.stream,
            json::number_after(tail, "\"prompt_tokens\":"),
            json::number_after(tail, "\"completion_tokens\":"),
        );
        let _ = self.app.usage.try_send(line);
    }
}

fn quoted(text: &str) -> String {
    serde_json::Value::from(text).to_string()
}

struct Relay {
    upstream: Pin<Box<dyn Stream<Item = reqwest::Result<Bytes>> + Send>>,
    tail: Vec<u8>,
    idle: Pin<Box<tokio::time::Sleep>>,
    idle_for: Duration,
    record: Record,
}

impl Stream for Relay {
    type Item = Result<Bytes, std::io::Error>;

    fn poll_next(mut self: Pin<&mut Self>, context: &mut Context<'_>) -> Poll<Option<Self::Item>> {
        let this = &mut *self;
        match this.upstream.poll_next_unpin(context) {
            Poll::Ready(Some(Ok(piece))) => {
                if this.record.endpoint != 2 {
                    keep_tail(&mut this.tail, &piece);
                }
                this.idle.as_mut().reset(tokio::time::Instant::now() + this.idle_for);
                Poll::Ready(Some(Ok(piece)))
            }
            Poll::Ready(Some(Err(error))) => Poll::Ready(Some(Err(std::io::Error::other(error)))),
            Poll::Ready(None) => Poll::Ready(None),
            Poll::Pending => match this.idle.as_mut().poll_unpin(context) {
                Poll::Ready(()) => Poll::Ready(Some(Err(std::io::Error::from(std::io::ErrorKind::TimedOut)))),
                Poll::Pending => Poll::Pending,
            },
        }
    }
}

impl Drop for Relay {
    fn drop(&mut self) {
        self.record.finish(&self.tail);
    }
}

fn keep_tail(tail: &mut Vec<u8>, piece: &[u8]) {
    if piece.len() >= TAIL_KEEP {
        tail.clear();
        tail.extend_from_slice(&piece[piece.len() - TAIL_KEEP..]);
        return;
    }
    if tail.len() + piece.len() > TAIL_KEEP * 2 {
        tail.drain(..tail.len() - TAIL_KEEP);
    }
    tail.extend_from_slice(piece);
}

fn reply(status: StatusCode, content_type: &'static str, body: impl Into<Body>) -> Response<Body> {
    let mut response = Response::new(body.into());
    *response.status_mut() = status;
    response.headers_mut().insert(header::CONTENT_TYPE, HeaderValue::from_static(content_type));
    response
}

fn reply_error(status: StatusCode, code: &str, message: &str) -> Response<Body> {
    let body = format!("{{\"error\":{{\"message\":{},\"type\":{}}}}}", quoted(message), quoted(code));
    reply(status, "application/json", body)
}

fn header_text<'a>(headers: &'a HeaderMap, name: &str) -> &'a str {
    headers.get(name).and_then(|value| value.to_str().ok()).unwrap_or("")
}

fn caller_of(config: &Config, headers: &HeaderMap) -> Option<Caller> {
    let token = header_text(headers, "authorization").strip_prefix("Bearer ")?;
    let client = header_text(headers, "x-gateway-client").to_owned();
    if !config.master_key.is_empty() && token == config.master_key {
        return Some(Caller { name: "master".into(), user_path: "/".into(), allowed: Vec::new(), client });
    }
    let digest: String = Sha256::digest(token.as_bytes()).iter().map(|byte| format!("{byte:02x}")).collect();
    let key: &Key = config.keys.iter().find(|key| key.sha256 == digest)?;
    Some(Caller { name: key.name.clone(), user_path: key.user_path.clone(), allowed: key.allowed_models.clone(), client })
}

fn model_list(config: &Config, caller: &Caller) -> String {
    let entries: Vec<String> = config
        .models
        .iter()
        .filter(|model| caller.may_use(&model.name))
        .map(|model| format!("{{\"id\":{},\"object\":\"model\",\"owned_by\":\"gateway\"}}", quoted(&model.name)))
        .collect();
    format!("{{\"object\":\"list\",\"data\":[{}]}}", entries.join(","))
}

pub async fn handle(Shared(app): Shared<Arc<App>>, request: Request<Body>) -> Response<Body> {
    let (parts, body) = request.into_parts();
    let Ok(body) = axum::body::to_bytes(body, MAX_BODY).await else {
        return reply_error(StatusCode::PAYLOAD_TOO_LARGE, "invalid_request_error", "request body too large");
    };
    let path = parts.uri.path();
    if parts.method == Method::GET && path == "/health" {
        return reply(StatusCode::OK, "application/json", "{\"status\":\"ok\"}");
    }
    if parts.method == Method::GET && path == "/metrics" {
        let text = app.state().render(app.config.providers.iter().map(|p| p.name.as_str()), app.now_ns());
        return reply(StatusCode::OK, "text/plain; version=0.0.4", text);
    }
    let Some(caller) = caller_of(&app.config, &parts.headers) else {
        return reply_error(StatusCode::UNAUTHORIZED, "authentication_error", "invalid API key");
    };
    for (index, limit) in app.config.rate_limits.iter().enumerate() {
        let under = caller.user_path.strip_prefix(&limit.user_path).is_some_and(|rest| rest.is_empty() || rest.starts_with('/'));
        if !under {
            continue;
        }
        let now_s = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default().as_secs();
        let allowance = app.state().windows[index].take(limit.requests_per_minute, now_s);
        if let Allowance::Refused { retry_after_s } = allowance {
            let mut response = reply_error(StatusCode::TOO_MANY_REQUESTS, "rate_limit_error", "rate limit exceeded");
            let headers = response.headers_mut();
            headers.insert(header::RETRY_AFTER, HeaderValue::from(retry_after_s));
            headers.insert("x-ratelimit-limit-requests", HeaderValue::from(limit.requests_per_minute));
            headers.insert("x-ratelimit-remaining-requests", HeaderValue::from(0u64));
            return response;
        }
    }
    if parts.method == Method::GET && path == "/v1/models" {
        return reply(StatusCode::OK, "application/json", model_list(&app.config, &caller));
    }
    let endpoint = path.strip_prefix("/v1").and_then(|rest| ENDPOINTS.iter().position(|name| *name == rest));
    match endpoint {
        Some(endpoint) if parts.method == Method::POST => forward(app, parts.headers, body, caller, endpoint).await,
        _ => reply_error(StatusCode::NOT_FOUND, "not_found", "no such route"),
    }
}

fn retryable(status: u16) -> bool {
    matches!(status, 429 | 502 | 503 | 504)
}

async fn forward(app: Arc<App>, headers: HeaderMap, body: Bytes, caller: Caller, endpoint: usize) -> Response<Body> {
    let started = Instant::now();
    let multipart = endpoint == 3;
    let span = if multipart { json::multipart_model(&body) } else { json::top_level_value(&body, "model") };
    let Some(span) = span else {
        return reply_error(StatusCode::BAD_REQUEST, "invalid_request_error", "model is required");
    };
    let name = if multipart { String::from_utf8(body[span.clone()].to_vec()).ok() } else { json::unquote(&body[span.clone()]) };
    let Some(name) = name else {
        return reply_error(StatusCode::BAD_REQUEST, "invalid_request_error", "model must be a string");
    };
    let Some(model) = app.config.models.iter().position(|model| model.name == name) else {
        return reply_error(StatusCode::NOT_FOUND, "model_not_found", "unknown model");
    };
    if !caller.may_use(&name) {
        return reply_error(StatusCode::BAD_REQUEST, "invalid_request_error", "this key may not use that model");
    }
    let stream = endpoint == 0 && json::top_level_value(&body, "stream").is_some_and(|value| body[value.start] == b't');
    let mut record = Record {
        app: app.clone(),
        caller,
        endpoint,
        model: name,
        provider: String::new(),
        upstream_model: String::new(),
        status: 503,
        stream,
        started,
    };
    let config = &app.config;
    let route = &config.models[model];
    let deadline = Duration::from_secs(if route.attempt_timeout_s > 0 { route.attempt_timeout_s } else { config.timeout_s });
    let mut failure = 503u16;
    for (index, target) in route.targets.iter().enumerate() {
        let Some(provider) = config.providers.iter().position(|provider| provider.name == target.provider) else {
            continue;
        };
        if app.state().breakers[provider].is_open(app.now_ns()) {
            continue;
        }
        let upstream = &config.providers[provider];
        record.provider.clone_from(&upstream.name);
        record.upstream_model.clone_from(&target.model);
        let replacement = if multipart { target.model.clone() } else { quoted(&target.model) };
        let mut payload = Vec::with_capacity(body.len() + replacement.len());
        payload.extend_from_slice(&body[..span.start]);
        payload.extend_from_slice(replacement.as_bytes());
        payload.extend_from_slice(&body[span.end..]);
        if stream && json::top_level_value(&body, "stream_options").is_none() {
            json::append_member(&mut payload, "\"stream_options\":{\"include_usage\":true}");
        }
        let payload = Bytes::from(payload);
        let url = format!("{}{}", upstream.base_url, ENDPOINTS[endpoint]);
        let attempts = 1 + upstream.max_retries;
        for attempt in 0..attempts {
            if attempt > 0 {
                tokio::time::sleep(Duration::from_millis(250 << (attempt - 1))).await;
            }
            let began = app.now_ns();
            let mut outbound = app.client.post(&url).bearer_auth(&upstream.api_key).body(payload.clone());
            for name in [header::CONTENT_TYPE, header::ACCEPT] {
                if let Some(value) = headers.get(&name) {
                    outbound = outbound.header(name, value);
                }
            }
            let outcome = tokio::time::timeout(deadline, outbound.send()).await;
            let done = app.now_ns();
            let seen = match &outcome {
                Ok(Ok(response)) => response.status().as_u16(),
                _ => 0,
            };
            let healthy = seen > 0 && seen < 500 && seen != 429;
            app.state().breakers[provider].record(upstream, healthy, done - began, done);
            match outcome {
                Ok(Ok(answer)) => {
                    let try_again = retryable(seen) && attempt + 1 < attempts;
                    let move_on = seen >= 500 && index + 1 < route.targets.len() && !try_again;
                    if try_again {
                        failure = seen;
                        continue;
                    }
                    if move_on {
                        failure = seen;
                        break;
                    }
                    return relay(answer, record, Duration::from_secs(config.timeout_s));
                }
                Ok(Err(_)) => failure = 502,
                Err(_) => {
                    failure = 504;
                    break;
                }
            }
        }
    }
    record.status = failure;
    record.finish(&[]);
    let status = StatusCode::from_u16(failure).unwrap_or(StatusCode::BAD_GATEWAY);
    reply_error(status, "api_error", "no upstream could answer")
}

fn relay(answer: reqwest::Response, mut record: Record, idle_for: Duration) -> Response<Body> {
    let status = answer.status();
    record.status = status.as_u16();
    let mut headers = HeaderMap::new();
    for name in [header::CONTENT_TYPE, header::CONTENT_LENGTH, header::RETRY_AFTER] {
        if let Some(value) = answer.headers().get(&name) {
            headers.insert(name, value.clone());
        }
    }
    let relay = Relay {
        upstream: Box::pin(answer.bytes_stream()),
        tail: Vec::new(),
        idle: Box::pin(tokio::time::sleep(idle_for)),
        idle_for,
        record,
    };
    let mut response = Response::new(Body::from_stream(relay));
    *response.status_mut() = status;
    *response.headers_mut() = headers;
    response
}
