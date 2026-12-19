import unittest

from falseok import check_page


class LostSlugTests(unittest.TestCase):
    url = 'https://store.example/catalog/vintage-saxophone'
    body = '<title>Store</title><body>' + 'Explore our collection of new guitars and drums. ' * 100 + '</body>'

    def test_displaced_slug(self):
        for final, head in [('/catalog/', ''), ('/catalog/new-guitars', ''),
                            (None, '<link rel="canonical" href="/">')]:
            with self.subTest(final=final):
                r = check_page(head + self.body, url=self.url, final_url=final, status=200)
                self.assertEqual((r.verdict, r.action, r.confidence), ('soft_404', 'drop', 'low'))
                self.assertEqual([s.id for s in r.signals], ['lost-slug'])

    def test_long_page(self):
        body = '<title>Store</title><body>' + '<div>Explore new guitars and drums.</div>' * 5000 + '</body>'
        r = check_page(body, url=self.url, final_url='/catalog/')
        self.assertEqual(r.text_length, check_page(body).text_length)
        self.assertTrue(check_page(body + '<div>Vintage</div>', url=self.url, final_url='/catalog/').ok)

    def test_preserve(self):
        for changes in [dict(url=self.url + '?view=full'), dict(url='https://store.example/catalog/97234'),
                        dict(url='https://store.example/catalog/old-horn'), dict(final_url='/catalog/saxophones'),
                        dict(final_url='/new/arrivals'), dict(final_url='https://other.example/catalog/'),
                        dict(final_url=self.url+'/'), dict(final_url=None), dict(status=404),
                        dict(disable_ids=['lost-slug']), dict(allow_categories=['soft_404']),
                        dict(html=self.body.replace('</body>', 'Antique saxophones</body>'))]:
            with self.subTest(changes=list(changes)):
                args = dict(html=self.body, url=self.url, final_url='/catalog/', status=200)
                args.update(changes)
                r = check_page(**args)
                self.assertEqual(r.verdict, 'http_error' if args['status'] == 404 else 'ok')

    def test_related_links_support_the_name(self):
        page = self.body + '<a href="/vintage-guitars">Old</a><a href="/saxophones">Reeds</a>'
        self.assertTrue(check_page(page, url=self.url, final_url='/catalog/').ok)

    def test_silent_fallback(self):
        # A navigation directory with many distinct letter pairs and a bare echo in the metadata.
        codes = ''.join(f'<a href="/{a}{b}">Item</a>' for a in 'abcdefghijklmnop' for b in 'abcdefghijklmnop')
        url = 'https://store.example/squxyz-wvutrq'
        page = '<link rel="canonical" href="' + url + '">' + self.body + codes
        r = check_page(page, url=url)
        self.assertEqual((r.verdict, r.confidence, r.signals[0].id if r.signals else None),
                         ('soft_404', 'low', 'lost-slug'))
        self.assertTrue(check_page(page, url=url, disable_ids=['lost-slug']).ok)
        self.assertTrue(check_page(page, url=url, allow_categories=['soft_404']).ok)
        self.assertTrue(check_page(page, url=url+'?id=22').ok)
        self.assertTrue(check_page(self.body, url=url).ok)
        self.assertTrue(check_page(page + '<p>Squxyz</p>', url=url).ok)
        self.assertTrue(check_page('<p>' + 'перевод ' * 600 + '</p>' + codes, url=url).ok)

    def test_named_landing(self):
        page = self.body.replace('Store', 'Página inicial | Store')
        for path, target in [('/pt-br/pagina-inicial', '/pt-br/'),
                             ('/catalog/coffee-makers', 'https://coffeemakers.example/')]:
            r = check_page(page, url='https://store.example'+path, final_url=target)
            self.assertEqual((r.verdict, r.confidence), ('ok', 'medium'))
        for path in ['/pt-br/pagina', '/pt-br/pagina-inicial?id=4', '/pt-br/other']:
            r = check_page(page, url='https://store.example'+path, final_url='/pt-br/')
            self.assertEqual(r.verdict, 'soft_404')
        self.assertFalse(check_page(page, url='https://store.example/pt-br/pagina-inicial',
                                    final_url='/pt-br/', status=404).ok)

    def test_opaque_ids(self):
        for leaf in ['squXyzab-wvutRqyz', 'decafabe-feedface']:
            r = check_page(self.body, url='https://store.example/catalog/' + leaf, final_url='/catalog/')
            self.assertTrue(r.ok)
