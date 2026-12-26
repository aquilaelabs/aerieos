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
    _sign_in_elsewhere = server.Handler._sign_in_elsewhere
    _sign_out_elsewhere = server.Handler._sign_out_elsewhere

    def __init__(self, headers):
        self.headers = {"Host": "box:7680"} | headers


def why(**headers):
    return server.Handler._get_cross_site(Asker({k.replace("_", "-"): v for k, v in headers.items()}))


def signs_in(**headers):
    return server.Handler._sign_in_elsewhere(Asker({k.replace("_", "-"): v for k, v in headers.items()}))


def signs_out(**headers):
    return server.Handler._sign_out_elsewhere(Asker({k.replace("_", "-"): v for k, v in headers.items()}))


class SignInAndOut(unittest.TestCase):
    """A sign-in posted, or the sign-out's link followed, from another
    site's page. Both asked the browser's own word and nothing else, which
    it sends only over https: over plain http any page signed a visitor's
    browser into its author's account here, or out of their own."""

    def test_a_sign_in_from_another_origin_is_refused_where_the_browser_says_nothing(self):
        self.assertTrue(signs_in(Origin="http://evil.example"))
        self.assertTrue(signs_in(Origin="null"), "a sandboxed page's form")
        self.assertTrue(signs_in(Origin="http://box:3000"), "another origin of the same host")
        self.assertTrue(signs_in(Sec_Fetch_Site="cross-site"))
        self.assertTrue(signs_in(Sec_Fetch_Site="same-site"))

    def test_this_dashboards_own_page_and_a_client_that_is_no_page_sign_in(self):
        self.assertFalse(signs_in(Origin="http://box:7680"))
        self.assertFalse(signs_in(Sec_Fetch_Site="same-origin", Origin="http://box:7680"))
        self.assertFalse(signs_in(), "the app and a tool send no Origin")
        self.assertFalse(signs_in(Origin="https://dash.example", X_Forwarded_Host="dash.example"), "behind a proxy")
        self.assertFalse(signs_in(Sec_Fetch_Site="same-origin", Origin="http://elsewhere.example"), "the browser's word wins")

    def test_the_sign_out_followed_from_another_sites_page_signs_nobody_out(self):
        self.assertTrue(signs_out(Referer="http://evil.example/page"))
        self.assertTrue(signs_out(Sec_Fetch_Site="cross-site"))
        self.assertFalse(signs_out(Referer="http://box:7680/"))
        self.assertFalse(signs_out(), "typed, or from a bookmark")
        self.assertFalse(signs_out(Sec_Fetch_Site="none"))

    def test_the_doors_ask_them_and_the_cookie_is_cleared_only_for_a_browser_that_sent_one(self):
        import inspect
        self.assertIn("self._sign_in_elsewhere()", inspect.getsource(server.Handler._post))
        self.assertIn("self._sign_out_elsewhere()", inspect.getsource(server.Handler._get))
        body = inspect.getsource(server.Handler._logout)
        self.assertLess(body.index('== "bb_session" for part in'), body.index("Max-Age=0"))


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
