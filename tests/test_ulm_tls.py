import ssl
import unittest

from job_rss.ulm_tls import context_for_url


class UlmTlsTests(unittest.TestCase):
    def test_ulm_context_preserves_server_and_hostname_verification(self):
        context = context_for_url("https://bewerbung.ulm.de/index")
        self.assertIsNotNone(context)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)

    def test_context_does_not_apply_to_other_hosts(self):
        self.assertIsNone(context_for_url("https://bewerbung.ulm.de.evil.example/index"))
        self.assertIsNone(context_for_url("http://bewerbung.ulm.de/index"))

