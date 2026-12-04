import unittest

from assistant_retirement import disable_worker, request_desk_link


class AssistantRetirement(unittest.TestCase):
    def test_replaces_legacy_link_and_preserves_crm_controls(self):
        html = (b'<a class="btn small" href="/w/?from=crm">\xd0\x9c\xd0\xbe\xd0\xb9</a>'
                b'<a id="add-top" href="#add">Add</a>')
        replaced = request_desk_link(html)
        self.assertIn(b'href="/request-desk/"', replaced)
        self.assertNotIn(b'href="/w/', replaced)
        self.assertIn(b'<a id="add-top" href="#add">Add</a>', replaced)
        self.assertEqual(request_desk_link(replaced), replaced)


    def test_only_assistant_worker_is_removed(self):
        def other(app):
            pass

        def _service(app):
            pass

        _service.__module__ = "assistant_proxy"
        handlers = [other, _service]
        disable_worker(handlers)
        self.assertEqual(handlers, [other])

    def test_new_crm_gets_the_button_without_legacy_link(self):
        original = b'<a id="add-top" href="#add">Add</a>'
        self.assertIn(b'href="/request-desk/"', request_desk_link(original))
        self.assertEqual(request_desk_link(b"<h1>Login</h1>"), b"<h1>Login</h1>")
