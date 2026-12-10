"""A read of /api/ signed in by the cookie is refused from a page of another
origin. Sec-Fetch-Site says where it came from where the browser sends it;
over plain http it does not, and an Origin or a Referer that is there is
held to the Host instead."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import server  # noqa: E402


class Asker:
    _ws_cross_origin = server.Handler._ws_cross_origin
    _referer_elsewhere = server.Handler._referer_elsewhere

    def __init__(self, headers):
        self.headers = {"Host": "box:7680"} | headers


def why(**headers):
    return server.Handler._get_cross_site(Asker({k.replace("_", "-"): v for k, v in headers.items()}))


class GetCrossSite(unittest.TestCase):
    def test_the_browser_s_own_word(self):
        self.assertTrue(why(Sec_Fetch_Site="cross-site"))
        self.assertTrue(why(Sec_Fetch_Site="same-site"))
        self.assertEqual(why(Sec_Fetch_Site="same-origin"), "")
        self.assertEqual(why(Sec_Fetch_Site="none"), "")

    def test_without_it_the_origin_is_held_to_the_host(self):
        self.assertTrue(why(Origin="http://box:3000"))
        self.assertEqual(why(Origin="http://box:7680"), "")

    def test_without_it_the_referer_is_held_to_the_host(self):
        self.assertTrue(why(Referer="http://box:3000/page"))
        self.assertTrue(why(Referer="http://elsewhere.example/"))
        self.assertEqual(why(Referer="http://box:7680/"), "")

    def test_a_proxy_s_forwarded_host_counts_as_the_host(self):
        self.assertEqual(why(Referer="https://dash.example/", X_Forwarded_Host="dash.example"), "")

    def test_neither_header_is_an_address_typed_or_a_tool(self):
        self.assertEqual(why(), "")

    def test_the_browser_s_word_wins_over_a_referer(self):
        self.assertEqual(why(Sec_Fetch_Site="same-origin", Referer="http://box:3000/"), "")

    def test_a_client_with_its_own_token_is_not_a_page(self):
        self.assertEqual(why(Authorization="Bearer t", Origin="http://box:3000", Sec_Fetch_Site="cross-site"), "")


if __name__ == "__main__":
    unittest.main()
