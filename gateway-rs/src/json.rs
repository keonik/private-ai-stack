use std::ops::Range;

fn skip_ws(d: &[u8], mut i: usize) -> usize {
    while i < d.len() && matches!(d[i], b' ' | b'\n' | b'\r' | b'\t') {
        i += 1;
    }
    i
}

fn skip_string(d: &[u8], at: usize) -> usize {
    let mut i = at + 1;
    while i < d.len() {
        match d[i] {
            b'\\' => i += 2,
            b'"' => return i + 1,
            _ => i += 1,
        }
    }
    d.len()
}

fn skip_value(d: &[u8], at: usize) -> usize {
    if at >= d.len() {
        return d.len();
    }
    if d[at] == b'"' {
        return skip_string(d, at);
    }
    let mut i = at;
    if matches!(d[at], b'{' | b'[') {
        let mut depth = 0u64;
        while i < d.len() {
            if d[i] == b'"' {
                i = skip_string(d, i);
                continue;
            }
            match d[i] {
                b'{' | b'[' => depth += 1,
                b'}' | b']' => {
                    depth -= 1;
                    if depth == 0 {
                        return i + 1;
                    }
                }
                _ => {}
            }
            i += 1;
        }
        return d.len();
    }
    while i < d.len() && !matches!(d[i], b',' | b'}' | b']' | b' ' | b'\n' | b'\r') {
        i += 1;
    }
    i
}

pub fn top_level_value(d: &[u8], key: &str) -> Option<Range<usize>> {
    let mut i = skip_ws(d, 0);
    if d.get(i) != Some(&b'{') {
        return None;
    }
    i = skip_ws(d, i + 1);
    let mut found = None;
    while d.get(i) == Some(&b'"') {
        let key_end = skip_string(d, i);
        if key_end >= d.len() {
            return None;
        }
        let matches = d[i + 1..key_end - 1] == *key.as_bytes();
        i = skip_ws(d, key_end);
        if d.get(i) != Some(&b':') {
            return None;
        }
        i = skip_ws(d, i + 1);
        let end = skip_value(d, i);
        if matches {
            found = Some(i..end);
        }
        i = skip_ws(d, end);
        match d.get(i) {
            Some(b',') => i = skip_ws(d, i + 1),
            Some(b'}') => return found,
            _ => return None,
        }
    }
    if d.get(i) == Some(&b'}') { found } else { None }
}

pub fn append_member(object: &mut Vec<u8>, member: &str) {
    let Some(close) = object.iter().rposition(|byte| *byte == b'}') else {
        return;
    };
    let tail = object.split_off(close);
    object.push(b',');
    object.extend_from_slice(member.as_bytes());
    object.extend_from_slice(&tail);
}

pub fn unquote(d: &[u8]) -> Option<String> {
    if d.len() < 2 || d[0] != b'"' || d[d.len() - 1] != b'"' {
        return None;
    }
    let mut out = Vec::with_capacity(d.len());
    let mut i = 1;
    while i < d.len() - 1 {
        if d[i] == b'\\' {
            i += 1;
        }
        out.push(d[i]);
        i += 1;
    }
    String::from_utf8(out).ok()
}

pub fn number_after(d: &[u8], marker: &str) -> u64 {
    let marker = marker.as_bytes();
    let Some(last) = d.windows(marker.len()).rposition(|window| window == marker) else {
        return 0;
    };
    let start = skip_ws(d, last + marker.len());
    d[start..]
        .iter()
        .take_while(|byte| byte.is_ascii_digit())
        .fold(0u64, |n, byte| n.saturating_mul(10).saturating_add(u64::from(byte - b'0')))
}

pub fn multipart_model(body: &[u8]) -> Option<Range<usize>> {
    let find = |from: usize, needle: &[u8]| body[from..].windows(needle.len()).position(|w| w == needle).map(|at| from + at);
    let name = find(0, b"name=\"model\"")?;
    let from = find(name, b"\r\n\r\n")? + 4;
    let to = find(from, b"\r\n--")?;
    Some(from..to)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn replaces_only_the_top_level_model() {
        let body = br#"{"messages":[{"model":"inner","content":"\"model\": no"}], "model" : "local/chat","stream":true}"#;
        let span = top_level_value(body, "model").unwrap();
        assert_eq!(unquote(&body[span]).unwrap(), "local/chat");
    }

    #[test]
    fn refuses_a_body_that_is_not_an_object() {
        assert!(top_level_value(b"[1]", "model").is_none());
        assert!(top_level_value(br#"{"model":"a""#, "model").is_none());
    }

    #[test]
    fn reads_the_last_usage_figure() {
        assert_eq!(number_after(br#"{"prompt_tokens":1}{"prompt_tokens": 42,"x":1}"#, "\"prompt_tokens\":"), 42);
    }
}
