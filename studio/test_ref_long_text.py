"""The long-text path must preserve every credential screening rule."""
import unittest

import privacy


class LongText(unittest.TestCase):
    def test_all_shapes_at_long_offsets(self):
        blocks = ['-----BEGIN ' + 'OPENSSH PRIVATE KEY-----',
                  'AUTHORIZATION: Basic fixture', 'Bearer ' + 'x' * 16,
                  'https://example:fiction@example.invalid']
        blocks.extend(prefix + 'X' * 16 for prefix in (
            'gh' + 'p_', 'github' + '_pat_', 'sk' + '-', 'xox' + 'b-',
            'A' + 'KIA', 'A' + 'SIA'))
        blocks.extend(key + ' = "fictional"' for key in (
            'apiKey', 'access_token', 'refreshToken', 'auth-token', 'client_secret',
            'private key', 'secretAccessKey', 'password', 'passwd'))
        for value in blocks:
            with self.subTest(value=value):
                self.assertTrue(privacy._PATTERN.search(value))
                for offset in (0, 8189, 20001):
                    with self.assertRaises(privacy.Sensitive):
                        privacy.screen('a' * offset + ' ' + value.swapcase() + ' ' + 'b' * 8200)

    def test_encoded_marker_and_recovery(self):
        plain = 'The hillside is still. ' * 1000
        with self.assertRaises(privacy.Sensitive):
            privacy.screen(plain + r'pass\u0077ord = "fiction"')
        privacy.screen(plain + 'How to reset a password.')
        privacy.screen(plain)
