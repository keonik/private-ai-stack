FROM rust:1.100.1-trixie AS build
WORKDIR /src
COPY Cargo.toml Cargo.lock ./
COPY src src
RUN cargo build --release --locked

FROM debian:trixie-slim
COPY --from=build /src/target/release/gateway /gateway
USER 65532
ENTRYPOINT ["/gateway"]
