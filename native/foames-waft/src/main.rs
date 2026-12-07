// Copyright (c) 2026 CLR Technologies Inc. and contributors
// SPDX-License-Identifier: Apache-2.0

//! foames-waft CLI: run the simulator/sender loop against foaMES Core.
//!
//!     foames-waft run --config waft.json [--once]
//!     foames-waft bench --config waft.json --duration 10
//!
//! The webhook secret is read from the environment variable named by
//! `secret_env` in the config (e.g. FOAMES_WEBHOOK_SECRET); it is never taken
//! on the command line, written to files or logged.

use foames_waft::batcher::Batcher;
use foames_waft::config::Config;
use foames_waft::sender::{ReqwestTransport, Sender};
use foames_waft::sim::Simulator;
use std::path::PathBuf;
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(String::as_str) {
        Some("run") => run(&args),
        Some("bench") => bench(&args),
        _ => {
            eprintln!("usage: foames-waft run --config <file> [--once] | bench --config <file> --duration <secs>");
            ExitCode::from(2)
        }
    }
}

fn parse_args(args: &[String]) -> (PathBuf, Option<u64>, bool) {
    let mut config = None;
    let mut duration = None;
    let mut once = false;
    let mut i = 2;
    while i < args.len() {
        match args[i].as_str() {
            "--config" => {
                i += 1;
                config = args.get(i).map(PathBuf::from);
            }
            "--duration" => {
                i += 1;
                duration = args.get(i).and_then(|s| s.parse().ok());
            }
            "--once" => once = true,
            _ => {}
        }
        i += 1;
    }
    (config.unwrap_or_else(|| PathBuf::from("waft.json")), duration, once)
}

fn load(args: &[String]) -> Result<(Config, String), String> {
    let (path, _, _) = parse_args(args);
    let cfg = Config::load(&path).map_err(|e| e.to_string())?;
    let secret = cfg.secret_from_process().map_err(|e| e.to_string())?;
    Ok((cfg, secret))
}

fn run(args: &[String]) -> ExitCode {
    let (_, _, once) = parse_args(args);
    let (cfg, secret) = match load(args) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("config: {e}");
            return ExitCode::from(2);
        }
    };
    if cfg.sample_rate_hz == 0 {
        eprintln!("config: sample_rate_hz is 0; nothing to send");
        return ExitCode::from(2);
    }
    let transport = match ReqwestTransport::new() {
        Ok(t) => t,
        Err(e) => {
            eprintln!("transport: {e}");
            return ExitCode::from(1);
        }
    };
    let mut sender = Sender::new(&cfg.endpoint, &secret, &transport, cfg.timeout());
    let mut batcher = Batcher::new(cfg.max_buffer, cfg.batch_size);
    let mut sim = Simulator::new(&cfg.machine, cfg.sample_rate_hz);
    let flush = cfg.flush_interval();
    let mut last_flush = Instant::now();
    // Events the endpoint rejected outright; a one-shot run with any of them fails.
    let mut rejected: u64 = 0;

    loop {
        for event in sim.poll() {
            batcher.push(event);
        }
        if batcher.len() >= cfg.batch_size || last_flush.elapsed() >= flush {
            let batch = batcher.drain_batch();
            if !batch.is_empty() {
                if let Err(e) = sender.send_batch(&batch) {
                    if e.is_retryable() {
                        eprintln!("send: {e} ({} events requeued)", batch.len());
                        // Requeue at the head so the next batch keeps FIFO sequence.
                        batcher.requeue_front(batch);
                    } else {
                        // A rejected batch is counted as failed and set aside, so newer
                        // telemetry keeps flowing behind it.
                        eprintln!("send: {e} ({} events rejected)", batch.len());
                        rejected += batch.len() as u64;
                    }
                }
            }
            last_flush = Instant::now();
        }
        if once {
            // One-shot mode: flush everything queued, then exit.
            let batch = batcher.drain_all(cfg.batch_size * 100);
            let sent = if batch.is_empty() {
                Ok(())
            } else {
                sender.send_batch(&batch).map_err(|e| {
                    let n = batch.len();
                    if e.is_retryable() {
                        batcher.requeue_front(batch);
                    } else {
                        rejected += n as u64;
                    }
                    format!("{e} ({n} events not delivered)")
                })
            };
            report(&sender, &batcher);
            return match one_shot_outcome(sent, rejected, batcher.len(), batcher.dropped) {
                Ok(()) => ExitCode::SUCCESS,
                Err(e) => {
                    eprintln!("waft --once failed: {e}");
                    ExitCode::from(1)
                }
            };
        }
        thread::sleep(Duration::from_millis(5));
    }
}

fn bench(args: &[String]) -> ExitCode {
    let (_, duration, _) = parse_args(args);
    let secs = duration.unwrap_or(10);
    let (cfg, secret) = match load(args) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("config: {e}");
            return ExitCode::from(2);
        }
    };
    let transport = match ReqwestTransport::new() {
        Ok(t) => t,
        Err(e) => {
            eprintln!("transport: {e}");
            return ExitCode::from(1);
        }
    };
    let mut sender = Sender::new(&cfg.endpoint, &secret, &transport, cfg.timeout());
    let mut batcher = Batcher::new(cfg.max_buffer, cfg.batch_size);
    let mut sim = Simulator::new(&cfg.machine, cfg.sample_rate_hz.max(1));
    let mut latencies: Vec<f64> = Vec::new();
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(secs) {
        for event in sim.poll() {
            batcher.push(event);
        }
        if batcher.len() >= cfg.batch_size {
            let batch = batcher.drain_batch();
            let t0 = Instant::now();
            match sender.send_batch(&batch) {
                Ok(()) => latencies.push(t0.elapsed().as_secs_f64() * 1000.0),
                Err(_) => {}
            }
        }
        thread::sleep(Duration::from_millis(2));
    }
    let batch = batcher.drain_all(cfg.batch_size * 100);
    if !batch.is_empty() {
        let t0 = Instant::now();
        if sender.send_batch(&batch).is_ok() {
            latencies.push(t0.elapsed().as_secs_f64() * 1000.0);
        }
    }
    latencies.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let p = |q: f64| -> f64 {
        if latencies.is_empty() {
            0.0
        } else {
            latencies[((latencies.len() - 1) as f64 * q) as usize]
        }
    };
    println!(
        "waft bench: {} events in {}s ({:.0}/s), batches={}, latency ms p50={:.1} p95={:.1} p99={:.1}, sent={} failed={} dropped={}",
        cfg.sample_rate_hz as u64 * secs,
        secs,
        cfg.sample_rate_hz as f64,
        latencies.len(),
        p(0.50),
        p(0.95),
        p(0.99),
        sender.sent,
        sender.failed,
        batcher.dropped,
    );
    ExitCode::SUCCESS
}

/// A one-shot run succeeds only when the final flush was delivered, no batch was rejected,
/// nothing is left in the buffer and no event was dropped. Schedulers and scripts read the exit code, so any lost or
/// undelivered event makes it non-zero.
fn one_shot_outcome(
    sent: Result<(), String>,
    rejected: u64,
    buffered: usize,
    dropped: u64,
) -> Result<(), String> {
    sent?;
    if rejected > 0 {
        return Err(format!("{rejected} events rejected by the endpoint"));
    }
    if buffered > 0 {
        return Err(format!("{buffered} events still buffered after the final flush"));
    }
    if dropped > 0 {
        return Err(format!("{dropped} events dropped because the buffer was full"));
    }
    Ok(())
}

fn report(sender: &Sender<impl foames_waft::sender::Transport>, batcher: &Batcher) {
    eprintln!(
        "waft: sent={} failed={} buffered={} dropped={}",
        sender.sent,
        sender.failed,
        batcher.len(),
        batcher.dropped
    );
}

#[cfg(test)]
mod tests {
    use super::one_shot_outcome;

    #[test]
    fn one_shot_succeeds_only_when_everything_was_delivered() {
        assert!(one_shot_outcome(Ok(()), 0, 0, 0).is_ok());
    }

    #[test]
    fn one_shot_reports_a_failed_final_send() {
        let err = one_shot_outcome(Err("http 503: busy (4 events not delivered)".into()), 0, 4, 0);
        assert!(err.unwrap_err().contains("503"));
    }

    #[test]
    fn one_shot_reports_events_left_in_the_buffer() {
        assert!(one_shot_outcome(Ok(()), 0, 7, 0).unwrap_err().contains("7 events still buffered"));
    }

    #[test]
    fn one_shot_reports_dropped_events() {
        assert!(one_shot_outcome(Ok(()), 0, 0, 3).unwrap_err().contains("3 events dropped"));
    }

    #[test]
    fn one_shot_reports_batches_rejected_before_the_final_flush() {
        let err = one_shot_outcome(Ok(()), 5, 0, 0).unwrap_err();
        assert!(err.contains("5 events rejected"));
    }
}
