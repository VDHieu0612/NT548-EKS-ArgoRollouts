import base64
from pathlib import Path
import socket
import ssl
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cloud import endpoint_probe


class EndpointProbeTests(unittest.TestCase):
    def setUp(self):
        self.state = {"endpoint": "https://fixture.eks.amazonaws.com", "certificateAuthority": {
            "data": base64.b64encode(b"fixture-ca").decode()}}
        self.tls = patch("cloud.ssl.create_default_context", return_value=MagicMock())
        self.context = self.tls.start().return_value
        self.addCleanup(self.tls.stop)

    def test_verified_tls_probe_uses_cluster_ca_and_hostname(self):
        with patch("cloud.socket.getaddrinfo", return_value=[(None, None, None, None, ("203.0.113.1", 443))]), patch("cloud.socket.create_connection") as connect:
            endpoint_probe(self.state)
            connect.assert_called_once_with(("203.0.113.1", 443), timeout=8)
            self.context.wrap_socket.assert_called_once()
            self.assertEqual(self.context.wrap_socket.call_args.kwargs["server_hostname"], "fixture.eks.amazonaws.com")

    def test_dns_failure_is_distinguished_from_authentication(self):
        with patch("cloud.socket.getaddrinfo", side_effect=socket.gaierror), patch("cloud.socket.create_connection") as connect:
            with self.assertRaisesRegex(ValueError, "DNS lookup failed"):
                endpoint_probe(self.state)
            connect.assert_not_called()

    def test_tcp_timeout_explains_cidr_and_routing_without_mutations(self):
        with patch("cloud.socket.getaddrinfo", return_value=[(None, None, None, None, ("203.0.113.1", 443))]), patch("cloud.socket.create_connection", side_effect=TimeoutError):
            with self.assertRaisesRegex(ValueError, "publicAccessCidrs.*no CIDR was changed"):
                endpoint_probe(self.state)

    def test_certificate_failure_never_disables_verification(self):
        self.context.wrap_socket.side_effect = ssl.SSLError()
        with patch("cloud.socket.getaddrinfo", return_value=[(None, None, None, None, ("203.0.113.1", 443))]), patch("cloud.socket.create_connection"):
            with self.assertRaisesRegex(ValueError, "do not disable TLS verification"):
                endpoint_probe(self.state)

    def test_retries_other_resolved_addresses(self):
        addresses = [(None, None, None, None, (ip, 443)) for ip in ("203.0.113.1", "203.0.113.2")]
        with patch("cloud.socket.getaddrinfo", return_value=addresses), patch("cloud.socket.create_connection", side_effect=[TimeoutError(), MagicMock()]) as connect:
            endpoint_probe(self.state)
            self.assertEqual(connect.call_count, 2)

    def test_bad_endpoint_or_ca_fails_without_network(self):
        with patch("cloud.socket.getaddrinfo") as dns:
            with self.assertRaisesRegex(ValueError, "HTTPS API endpoint"):
                endpoint_probe({**self.state, "endpoint": "http://fixture"})
            with self.assertRaisesRegex(ValueError, "certificate authority"):
                endpoint_probe({**self.state, "certificateAuthority": {"data": "invalid"}})
            dns.assert_not_called()
