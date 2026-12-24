use std::collections::BTreeMap;
use std::fmt::Write;

pub const ENDPOINTS: [&str; 4] = ["/chat/completions", "/embeddings", "/audio/speech", "/audio/transcriptions"];
const BOUNDS_MS: [u64; 10] = [5, 10, 25, 50, 100, 250, 1000, 5000, 30000, 300000];

#[derive(Clone, Copy, Default)]
pub struct Breaker {
    failures: u64,
    open_until_ns: u64,
}

impl Breaker {
    pub fn is_open(&self, now_ns: u64) -> bool {
        self.open_until_ns > now_ns
    }

    pub fn record(&mut self, config: &crate::config::Provider, ok: bool, took_ns: u64, now_ns: u64) {
        if config.breaker_failures == 0 {
            return;
        }
        let slow = config.breaker_slow_ms > 0 && took_ns > config.breaker_slow_ms * 1_000_000;
        if ok && !slow {
            *self = Breaker::default();
            return;
        }
        self.failures += 1;
        self.open_until_ns = if self.failures >= config.breaker_failures { now_ns + config.breaker_open_s * 1_000_000_000 } else { 0 };
    }
}

#[derive(Clone, Copy, Default)]
pub struct Window {
    minute: u64,
    count: u64,
}

pub enum Allowance {
    Allowed,
    Refused { retry_after_s: u64 },
}

impl Window {
    pub fn take(&mut self, limit: u64, now_s: u64) -> Allowance {
        let minute = now_s / 60;
        if self.minute != minute {
            *self = Window { minute, count: 0 };
        }
        if self.count >= limit {
            return Allowance::Refused { retry_after_s: 60 - now_s % 60 };
        }
        self.count += 1;
        Allowance::Allowed
    }
}

#[derive(Clone, Copy, Default)]
struct Histogram {
    count: u64,
    sum_ns: u64,
    buckets: [u64; 10],
}

#[derive(Default)]
pub struct State {
    pub breakers: Vec<Breaker>,
    pub windows: Vec<Window>,
    requests: BTreeMap<String, u64>,
    durations: [Histogram; 4],
}

impl State {
    pub fn new(providers: usize, limits: usize) -> State {
        State { breakers: vec![Breaker::default(); providers], windows: vec![Window::default(); limits], ..State::default() }
    }

    pub fn observe(&mut self, labels: String, endpoint: usize, took_ns: u64) {
        *self.requests.entry(labels).or_default() += 1;
        let histogram = &mut self.durations[endpoint];
        histogram.count += 1;
        histogram.sum_ns += took_ns;
        for (bucket, bound) in histogram.buckets.iter_mut().zip(BOUNDS_MS) {
            if took_ns <= bound * 1_000_000 {
                *bucket += 1;
            }
        }
    }

    pub fn render<'a>(&self, providers: impl Iterator<Item = &'a str>, now_ns: u64) -> String {
        let mut out = String::from("# TYPE gateway_requests_total counter\n");
        for (labels, count) in &self.requests {
            let _ = writeln!(out, "gateway_requests_total{{{labels}}} {count}");
        }
        out.push_str("# TYPE gateway_request_duration_seconds histogram\n");
        for (name, histogram) in ENDPOINTS.iter().zip(&self.durations) {
            for (bucket, bound) in histogram.buckets.iter().zip(BOUNDS_MS) {
                let _ = writeln!(out, "gateway_request_duration_seconds_bucket{{endpoint=\"{name}\",le=\"{}.{:03}\"}} {bucket}", bound / 1000, bound % 1000);
            }
            let _ = writeln!(out, "gateway_request_duration_seconds_bucket{{endpoint=\"{name}\",le=\"+Inf\"}} {}", histogram.count);
            let _ = writeln!(out, "gateway_request_duration_seconds_count{{endpoint=\"{name}\"}} {}", histogram.count);
            let sum_ms = histogram.sum_ns / 1_000_000;
            let _ = writeln!(out, "gateway_request_duration_seconds_sum{{endpoint=\"{name}\"}} {}.{:03}", sum_ms / 1000, sum_ms % 1000);
        }
        out.push_str("# TYPE gateway_circuit_breaker_state gauge\n");
        for (name, breaker) in providers.zip(&self.breakers) {
            let _ = writeln!(out, "gateway_circuit_breaker_state{{provider=\"{name}\"}} {}", if breaker.is_open(now_ns) { 2 } else { 0 });
        }
        out
    }
}
