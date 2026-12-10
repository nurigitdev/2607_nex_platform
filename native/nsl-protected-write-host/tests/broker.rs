use super::*;
use std::{net::TcpListener, thread};
fn new() -> Broker {
    Broker::new("127.0.0.1:1", "a".repeat(64), "hash".into()).unwrap()
}
#[test]
fn request_budget_and_response_identity_are_mandatory() {
    let b = new();
    b.count.store(10000, Ordering::SeqCst);
    assert!(b.packet("unit", ValueData::Null).is_err());
    let b = new();
    assert!(
        b.packet("unit", ValueData::String("x".repeat(8_388_608)))
            .is_err()
    );
    assert!(b.connect().is_err());
    for raw in [b"[".as_slice(),br#"{"request_hash":"wrong","result":null,"error":null}"#,br#"{"request_hash":"hash","result":{"access_token":"Bearer protected-test-credential"},"error":null}"#,br#"{"request_hash":"hash","result":null,"error":false}"#]{assert!(b.response(raw,"hash").is_err());}
    assert!(
        b.response(
            br#"{"request_hash":"hash","result":null,"error":null}"#,
            "hash"
        )
        .is_ok()
    );
}
fn malformed_size(size: u32, asynchronous: bool) {
    let listener = TcpListener::bind("127.0.0.1:0").unwrap();
    let address = listener.local_addr().unwrap();
    let worker = thread::spawn(move || {
        let (mut s, _) = listener.accept().unwrap();
        let mut len = [0; 4];
        s.read_exact(&mut len).unwrap();
        let mut raw = vec![0; u32::from_be_bytes(len) as usize];
        s.read_exact(&mut raw).unwrap();
        s.write_all(&size.to_be_bytes()).unwrap();
    });
    let b = Broker::new(&address.to_string(), "a".repeat(64), "hash".into()).unwrap();
    if asynchronous {
        let rt = tokio::runtime::Builder::new_current_thread()
            .enable_time()
            .build()
            .unwrap();
        assert!(
            rt.block_on(b.async_call("unit", ValueData::Null, Cancel::None))
                .is_err()
        );
    } else {
        assert!(b.call("unit", ValueData::Null).is_err());
    }
    worker.join().unwrap();
}
#[test]
fn synchronous_and_async_frames_bound_allocation() {
    for asynchronous in [false, true] {
        for size in [0, 8_388_609] {
            malformed_size(size, asynchronous);
        }
    }
}

#[test]
fn explicit_cancellation_and_deadline_wait_for_final_transport() {
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_time()
        .build()
        .unwrap();
    for mode in ["cancel", "late", "eof", "deadline"] {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let mut client = TcpStream::connect(listener.local_addr().unwrap()).unwrap();
        let (mut peer, _) = listener.accept().unwrap();
        client
            .set_read_timeout(Some(Duration::from_millis(5)))
            .unwrap();
        let worker = thread::spawn(move || match mode {
            "cancel" => {
                let mut c = [0; 1];
                peer.read_exact(&mut c).unwrap();
                assert_eq!(c, [1]);
                peer.write_all(b"x").unwrap();
            }
            "late" => {
                thread::sleep(Duration::from_millis(30));
                peer.write_all(b"x").unwrap();
            }
            _ => {}
        });
        let cancel = nsl_write::WriteCancellationSignal::default();
        if mode == "cancel" {
            cancel.request();
        }
        let mut notified = false;
        let mut data = [0];
        let deadline = if mode == "deadline" {
            Instant::now()
        } else {
            Instant::now() + Duration::from_secs(1)
        };
        let result = rt.block_on(transfer(
            &mut client,
            &mut data,
            false,
            &Cancel::Write(cancel),
            &mut notified,
            deadline,
        ));
        if matches!(mode, "eof" | "deadline") {
            assert!(result.is_err());
        } else {
            assert!(result.is_ok());
            assert_eq!(data, b"x"[..]);
        }
        assert_eq!(notified, mode == "cancel");
        worker.join().unwrap();
    }
    let read = CancellationSignal::default();
    read.request();
    assert!(Cancel::Read(read).requested());
}

#[test]
fn interrupted_frame_header_body_and_write_are_not_provider_receipts() {
    for mode in ["header", "body", "write"] {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let address = listener.local_addr().unwrap();
        let worker = thread::spawn(move || {
            let (mut s, _) = listener.accept().unwrap();
            if mode != "write" {
                let mut len = [0; 4];
                s.read_exact(&mut len).unwrap();
                let mut raw = vec![0; u32::from_be_bytes(len) as usize];
                s.read_exact(&mut raw).unwrap();
                if mode == "body" {
                    s.write_all(&10_u32.to_be_bytes()).unwrap();
                }
            }
        });
        let b = Broker::new(&address.to_string(), "a".repeat(64), "hash".into()).unwrap();
        let args = if mode == "write" {
            ValueData::String("x".repeat(7_000_000))
        } else {
            ValueData::Null
        };
        assert!(b.call("unit", args).is_err());
        worker.join().unwrap();
    }
}
