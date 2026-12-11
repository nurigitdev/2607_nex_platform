use crate::{HResult, HostError, bad, data::*, digest, obj};
use nsl_core::*;
use nsl_runtime::CancellationSignal;
use nsl_write::WriteCancellationSignal;
use std::{
    io::{Read, Write},
    net::{SocketAddr, TcpStream},
    sync::atomic::{AtomicU64, Ordering},
    time::{Duration, Instant},
};
pub enum Cancel {
    Read(CancellationSignal),
    Write(WriteCancellationSignal),
    None,
}
impl Cancel {
    fn requested(&self) -> bool {
        match self {
            Self::Read(s) => s.is_requested(),
            Self::Write(s) => s.is_requested(),
            Self::None => false,
        }
    }
}
pub struct Broker {
    address: SocketAddr,
    nonce: String,
    input_hash: String,
    count: AtomicU64,
}
impl Broker {
    pub fn new(address: &str, nonce: String, input_hash: String) -> HResult<Self> {
        let address: SocketAddr = address.parse().map_err(|_| bad())?;
        if !address.ip().is_loopback()
            || address.port() == 0
            || nonce.len() != 64
            || !nonce.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err(bad());
        }
        Ok(Self {
            address,
            nonce,
            input_hash,
            count: AtomicU64::new(0),
        })
    }
    fn packet(&self, method: &str, args: ValueData) -> HResult<(Vec<u8>, String)> {
        let seq = self.count.fetch_add(1, Ordering::SeqCst);
        if seq >= 10000 {
            return Err(HostError("$.broker.limit"));
        }
        let v = obj([
            ("method", method.into()),
            ("arguments", args),
            ("input_hash", self.input_hash.as_str().into()),
            ("session_nonce", self.nonce.as_str().into()),
            ("sequence", ValueData::Number((seq as i64).into())),
        ]);
        let raw = canonical_json(&v).map_err(|_| bad())?;
        if raw.len() > 8_388_608 {
            return Err(bad());
        }
        let hash = digest(&raw);
        let mut packet = (raw.len() as u32).to_be_bytes().to_vec();
        packet.extend(raw);
        Ok((packet, hash))
    }
    fn connect(&self) -> HResult<TcpStream> {
        TcpStream::connect_timeout(&self.address, Duration::from_secs(1))
            .map_err(|_| HostError("$.broker.connection"))
    }
    fn response(&self, raw: &[u8], hash: &str) -> HResult<ValueData> {
        let v = parse_json_with_limits(raw, nsl_cli::runner_limits().json).map_err(|_| bad())?;
        ensure_no_credential_material(&v).map_err(|_| bad())?;
        let o = exact(&v, &["request_hash", "result", "error"], &[])?;
        if text(o, "request_hash")? != hash {
            return Err(HostError("$.broker.response"));
        }
        if o["error"] != ValueData::Null {
            return Err(HostError(match string(&o["error"])? {
                "PROVIDER_CANCELLED" => "$.provider.cancelled",
                "PROVIDER_TIMEOUT" => "$.provider.timeout",
                "PROVIDER_CONNECTION_LOST" => "$.provider.connection_lost",
                "PROVIDER_EXCEPTION" => "$.provider.exception",
                _ => "$.broker.response",
            }));
        }
        Ok(o["result"].clone())
    }
    pub fn call(&self, method: &str, args: ValueData) -> HResult<ValueData> {
        let (raw, hash) = self.packet(method, args)?;
        let mut stream = self.connect()?;
        stream
            .set_read_timeout(Some(Duration::from_secs(5)))
            .map_err(|_| bad())?;
        stream
            .set_write_timeout(Some(Duration::from_secs(5)))
            .map_err(|_| bad())?;
        stream.write_all(&raw).map_err(|_| bad())?;
        let mut len = [0; 4];
        stream.read_exact(&mut len).map_err(|_| bad())?;
        let n = u32::from_be_bytes(len) as usize;
        if n == 0 || n > 8_388_608 {
            return Err(bad());
        }
        let mut raw = vec![0; n];
        stream.read_exact(&mut raw).map_err(|_| bad())?;
        self.response(&raw, &hash)
    }
    pub async fn async_call(
        &self,
        method: &str,
        args: ValueData,
        cancel: Cancel,
    ) -> HResult<ValueData> {
        let (mut raw, hash) = self.packet(method, args)?;
        let mut stream = self.connect()?;
        stream
            .set_read_timeout(Some(Duration::from_millis(20)))
            .map_err(|_| bad())?;
        stream
            .set_write_timeout(Some(Duration::from_millis(20)))
            .map_err(|_| bad())?;
        let deadline = Instant::now() + Duration::from_secs(30);
        let mut notified = false;
        transfer(
            &mut stream,
            &mut raw,
            true,
            &cancel,
            &mut notified,
            deadline,
        )
        .await?;
        let mut len = [0; 4];
        transfer(
            &mut stream,
            &mut len,
            false,
            &cancel,
            &mut notified,
            deadline,
        )
        .await?;
        let n = u32::from_be_bytes(len) as usize;
        if n == 0 || n > 8_388_608 {
            return Err(bad());
        }
        let mut raw = vec![0; n];
        transfer(
            &mut stream,
            &mut raw,
            false,
            &cancel,
            &mut notified,
            deadline,
        )
        .await?;
        self.response(&raw, &hash)
    }
}
async fn transfer(
    s: &mut TcpStream,
    b: &mut [u8],
    write: bool,
    c: &Cancel,
    notified: &mut bool,
    deadline: Instant,
) -> HResult<()> {
    let mut at = 0;
    while at < b.len() {
        if Instant::now() >= deadline {
            return Err(HostError("$.broker.deadline"));
        }
        if !write && c.requested() && !*notified {
            match s.write(&[1]) {
                Ok(1) => *notified = true,
                Err(e)
                    if matches!(
                        e.kind(),
                        std::io::ErrorKind::WouldBlock
                            | std::io::ErrorKind::TimedOut
                            | std::io::ErrorKind::Interrupted
                    ) => {}
                _ => return Err(bad()),
            }
        }
        let r = if write {
            s.write(&b[at..])
        } else {
            s.read(&mut b[at..])
        };
        match r {
            Ok(0) => return Err(bad()),
            Ok(n) => at += n,
            Err(e)
                if matches!(
                    e.kind(),
                    std::io::ErrorKind::WouldBlock
                        | std::io::ErrorKind::TimedOut
                        | std::io::ErrorKind::Interrupted
                ) => {}
            Err(_) => return Err(bad()),
        }
        if at < b.len() {
            tokio::time::sleep(Duration::from_millis(1)).await;
        }
    }
    Ok(())
}
#[cfg(test)]
#[path = "../tests/broker.rs"]
mod tests;
