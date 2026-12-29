use super::*;

fn address(raw: &str) -> Result<String> {
    let authority = raw
        .strip_suffix('/')
        .unwrap_or(raw)
        .strip_prefix("https://")
        .context("重连需要 HTTPS 地址")?;
    let (host, port) = match authority.split_once(':') {
        Some((name, digits)) => {
            let n = digits.parse::<u16>().context("端口无效")?;
            ensure!(n > 0 && digits == n.to_string(), "端口无效");
            (name, n)
        }
        None => (authority, 443),
    };
    ensure!(
        host.len() <= 253
            && host.split('.').all(|label| {
                !label.is_empty()
                    && label.len() <= 63
                    && !label.starts_with('-')
                    && !label.ends_with('-')
                    && label
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b == b'-')
            }),
        "请只填写 HTTPS 域名或 IP 和可选端口"
    );
    let mut url = format!("https://{}", host.to_ascii_lowercase());
    if port != 443 {
        url.push_str(&format!(":{port}"));
    }
    Ok(url)
}

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub(super) fn digest(input: &[u8], secret: Option<&[u8]>) -> Result<String> {
    let mut out = [0u8; 32];
    let (algorithm, key, len) = match secret {
        None => (BCRYPT_SHA256_ALG_HANDLE, null(), 0),
        Some(k) => (
            BCRYPT_HMAC_SHA256_ALG_HANDLE,
            k.as_ptr(),
            u32::try_from(k.len())?,
        ),
    };
    // Windows CNG pseudo-handles are system-owned. BCryptHash consumes these slices synchronously.
    let status = unsafe {
        BCryptHash(
            algorithm,
            key,
            len,
            input.as_ptr(),
            u32::try_from(input.len())?,
            out.as_mut_ptr(),
            out.len() as u32,
        )
    };
    ensure!(status == 0, "Windows 无法验证工作台身份");
    Ok(hex(&out))
}

fn proof(device: &str, url: &str, nonce: &str) -> Result<String> {
    let key = digest(device.as_bytes(), None)?;
    let message = format!("cogniva-reconnect\n{url}\n{nonce}");
    digest(message.as_bytes(), Some(key.as_bytes()))
}

pub(super) fn verify_and_move(
    config: &mut V,
    raw: &str,
    send: impl FnOnce(&str, &str, &V, &str) -> Result<V>,
) -> Result<()> {
    let url = address(raw)?;
    let device = field(config, "key")?;
    ensure!(
        !field(config, "server")?.is_empty()
            && device.len() == 64
            && device.bytes().all(|b| b.is_ascii_hexdigit()),
        "原连接身份无效"
    );
    let mut random = [0u8; 32];
    getrandom::fill(&mut random).map_err(|_| anyhow::anyhow!("无法生成验证请求"))?;
    let nonce = hex(&random);
    let expected = proof(device, &url, &nonce)?;
    let response = send(&url, "", &json!({"nonce":nonce}), "reconnect")
        .context("未能验证新地址，原连接未更改")?;
    let received = field(&response, "proof")?.as_bytes();
    let same = received.len() == expected.len()
        && received
            .iter()
            .zip(expected.bytes())
            .fold(0u8, |diff, (&a, b)| diff | (a ^ b))
            == 0;
    ensure!(same, "无法确认是原工作台，原连接未更改");
    config["server"] = json!(url);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const URL: &str = "https://desk.example:8443";

    fn fixture() -> V {
        json!({"server":"https://192.0.2.1","key":"ab".repeat(32),
               "roots":["D:\\fixture"],"readonly":true,"extra":{"retain":1}})
    }

    #[test]
    fn backend_vector() -> Result<()> {
        // Independent Python hashlib / hmac fixture, including both newline separators.
        assert_eq!(
            proof(&"ab".repeat(32), URL, &"12".repeat(32))?,
            "ec6d120ee6ab38441812bc856094e1b5a6e4d79c2164e0041fcbb5618c8f6add"
        );
        Ok(())
    }

    #[test]
    fn only_nonce_leaves_before_proof_and_only_server_changes() -> Result<()> {
        let mut last = String::new();
        for (roots, readonly) in [(json!(["D:\\fixture"]), true), (json!(["*"]), false)] {
            let mut config = fixture();
            config["roots"] = roots;
            config["readonly"] = json!(readonly);
            let mut expected = config.clone();
            expected["server"] = json!(URL);
            verify_and_move(
                &mut config,
                "https://Desk.Example:8443/",
                |url, device, body, resource| {
                    assert_eq!((url, device, resource), (URL, "", "reconnect"));
                    let nonce = field(body, "nonce")?;
                    assert_eq!(*body, json!({"nonce":nonce}));
                    assert!(
                        nonce.len() == 64
                            && nonce
                                .bytes()
                                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
                    );
                    assert_ne!(last, nonce);
                    last = nonce.into();
                    Ok(json!({"proof":proof(&"ab".repeat(32),url,nonce)?}))
                },
            )?;
            assert_eq!(config, expected);
        }
        Ok(())
    }

    #[test]
    fn reject_unverified_without_mutation() {
        for case in 0..6 {
            let mut config = fixture();
            let result = verify_and_move(&mut config, URL, |url, _, body, _| {
                let nonce = field(body, "nonce")?;
                let key = "ab".repeat(32);
                match case {
                    0 => bail!("synthetic TLS failure"),
                    1 => Ok(json!({})),
                    2 => Ok(json!({"proof":"invalid"})),
                    3 => Ok(json!({"proof":proof(&key,"https://other.example",nonce)?})),
                    4 => Ok(json!({"proof":proof(&key,url,&"00".repeat(32))?})),
                    _ => Ok(json!({"proof":proof(&"cd".repeat(32),url,nonce)?})),
                }
            });
            assert!(result.is_err());
            assert_eq!(config, fixture());
        }
    }

    #[test]
    fn https_origin_only() -> Result<()> {
        assert_eq!(address("https://192.0.2.5:443/")?, "https://192.0.2.5");
        for raw in [
            "http://localhost:8080",
            "http://192.0.2.1",
            "https://",
            "https://desk.example/x",
            "https://user@desk.example",
            "https://desk.example?x",
            "https://desk.example#x",
            "https://desk.example:0",
            "https://desk.example:65536",
            "https://desk.example\n",
        ] {
            let mut config = fixture();
            assert!(
                verify_and_move(&mut config, raw, |_, _, _, _| panic!("unexpected request"))
                    .is_err()
            );
            assert_eq!(config, fixture());
        }
        Ok(())
    }
}
