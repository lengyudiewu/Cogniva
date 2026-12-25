disable_mlock = true
ui = false
api_addr = "http://openbao:8200"
cluster_addr = "https://openbao:8201"
listener "tcp" {
  address = "0.0.0.0:8200"
  tls_disable = true
}
storage "raft" {
  path = "/openbao/file"
  node_id = "cogniva"
}
seal "static" {
  current_key_id = "primary"
  current_key = "file:///seal/key"
}
